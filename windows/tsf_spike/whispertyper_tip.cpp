// WhisperTyper TSF text service — feasibility spike (not wired into the app).
//
// Each TSF thread that activates this text service opens a named pipe
//   \\.\pipe\WhisperTyperTip-<pid>-<tid>
// A client writes one message of UTF-16LE text; the service inserts it at the
// selection of the thread's focused document through a TSF edit session and
// replies with one ASCII line: "hr=0x........ ms=... note=...".
//
// Build two flavours: keyboard TIP (default) or speech-category TIP (/DWT_SPEECH),
// to learn whether a non-keyboard TIP is loaded beside the user's IME.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <msctf.h>
#include <olectl.h>
#include <strsafe.h>
#include <stdio.h>
#include <string>
#include <vector>

#ifdef WT_SPEECH
// {351b156d-3d42-4140-97fd-906a3a24dba7}
static const CLSID CLSID_WT = {0x351b156d, 0x3d42, 0x4140, {0x97, 0xfd, 0x90, 0x6a, 0x3a, 0x24, 0xdb, 0xa7}};
// {1086a89b-e78c-4de7-afbe-9008c20e5f61}
static const GUID GUID_WT_PROFILE = {0x1086a89b, 0xe78c, 0x4de7, {0xaf, 0xbe, 0x90, 0x08, 0xc2, 0x0e, 0x5f, 0x61}};
static const wchar_t WT_DESC[] = L"WhisperTyper Speech (spike)";
static const wchar_t WT_CLASS[] = L"WhisperTyperTipSpeechWnd";
static const GUID* const WT_CATEGORIES[] = {
    &GUID_TFCAT_TIP_SPEECH, &GUID_TFCAT_TIPCAP_IMMERSIVESUPPORT, &GUID_TFCAT_TIPCAP_SYSTRAYSUPPORT};
#else
// {6d788591-b4cf-4192-9e77-723aa6cc402b}
static const CLSID CLSID_WT = {0x6d788591, 0xb4cf, 0x4192, {0x9e, 0x77, 0x72, 0x3a, 0xa6, 0xcc, 0x40, 0x2b}};
// {0261679d-e0ad-477f-8690-d67d83361a04}
static const GUID GUID_WT_PROFILE = {0x0261679d, 0xe0ad, 0x477f, {0x86, 0x90, 0xd6, 0x7d, 0x83, 0x36, 0x1a, 0x4}};
static const wchar_t WT_DESC[] = L"WhisperTyper (spike)";
static const wchar_t WT_CLASS[] = L"WhisperTyperTipWnd";
static const GUID* const WT_CATEGORIES[] = {
    &GUID_TFCAT_TIP_KEYBOARD, &GUID_TFCAT_TIPCAP_IMMERSIVESUPPORT, &GUID_TFCAT_TIPCAP_SYSTRAYSUPPORT,
    &GUID_TFCAT_TIPCAP_UIELEMENTENABLED};
#endif

static const LANGID WT_LANGID = MAKELANGID(LANG_CHINESE, SUBLANG_CHINESE_TRADITIONAL);  // 0x0404
static const UINT WM_WT_INSERT = WM_APP + 1;

static HINSTANCE g_hInst = nullptr;
static LONG g_cDllRef = 0;

static double ElapsedMs(const LARGE_INTEGER& t0) {
    LARGE_INTEGER t, f;
    QueryPerformanceCounter(&t);
    QueryPerformanceFrequency(&f);
    return (t.QuadPart - t0.QuadPart) * 1000.0 / f.QuadPart;
}

// Shared between the pipe thread and the UI thread; manual refcount.
struct InsertRequest {
    std::wstring text;
    HANDLE done = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    HRESULT hr = E_PENDING;
    double ms = 0;
    const char* note = "pending";
    LARGE_INTEGER t0{};
    LONG ref = 1;
    void AddRef() { InterlockedIncrement(&ref); }
    void Release() {
        if (InterlockedDecrement(&ref) == 0) {
            CloseHandle(done);
            delete this;
        }
    }
    void Complete(HRESULT result, const char* why) {
        hr = result;
        note = why;
        ms = ElapsedMs(t0);
        SetEvent(done);
    }
};

// ------------------------------------------------------------ edit session
class EditSession : public ITfEditSession {
    LONG _ref = 1;
    ITfContext* _ctx;
    InsertRequest* _req;

public:
    EditSession(ITfContext* ctx, InsertRequest* req) : _ctx(ctx), _req(req) {
        _ctx->AddRef();
        _req->AddRef();
    }
    ~EditSession() {
        Finish(E_ABORT, "edit session never ran");
        _ctx->Release();
    }
    void Finish(HRESULT hr, const char* note) {
        if (!_req) return;
        _req->Complete(hr, note);
        _req->Release();
        _req = nullptr;
    }
    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) {
        if (!ppv) return E_INVALIDARG;
        if (riid == IID_IUnknown || riid == IID_ITfEditSession) {
            *ppv = static_cast<ITfEditSession*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() { return InterlockedIncrement(&_ref); }
    STDMETHODIMP_(ULONG) Release() {
        LONG r = InterlockedDecrement(&_ref);
        if (r == 0) delete this;
        return r;
    }
    STDMETHODIMP DoEditSession(TfEditCookie ec) {
        if (!_req) return E_UNEXPECTED;
        ITfInsertAtSelection* ias = nullptr;
        HRESULT hr = _ctx->QueryInterface(IID_ITfInsertAtSelection, (void**)&ias);
        if (FAILED(hr) || !ias) {
            Finish(FAILED(hr) ? hr : E_NOINTERFACE, "no ITfInsertAtSelection");
            return hr;
        }
        ITfRange* range = nullptr;
        hr = ias->InsertTextAtSelection(ec, 0, _req->text.c_str(), (LONG)_req->text.size(), &range);
        ias->Release();
        if (SUCCEEDED(hr) && range) {
            range->Collapse(ec, TF_ANCHOR_END);
            TF_SELECTION sel{};
            sel.range = range;
            sel.style.ase = TF_AE_NONE;
            sel.style.fInterimChar = FALSE;
            _ctx->SetSelection(ec, 1, &sel);
            range->Release();
        }
        Finish(hr, SUCCEEDED(hr) ? "inserted" : "InsertTextAtSelection failed");
        return hr;
    }
};

// ------------------------------------------------------------ text service
class TextService : public ITfTextInputProcessorEx {
    LONG _ref = 1;
    ITfThreadMgr* _tm = nullptr;
    TfClientId _cid = TF_CLIENTID_NULL;
    HWND _hwnd = nullptr;
    HANDLE _stop = nullptr;
    HANDLE _thread = nullptr;
    wchar_t _pipeName[128] = {};

    static void Fail(InsertRequest* req, HRESULT hr, const char* note) { req->Complete(hr, note); }

    // Wait for an overlapped operation; false on failure, stop, or timeout.
    bool Io(HANDLE pipe, OVERLAPPED& ov, BOOL started, DWORD timeout, DWORD* bytes) {
        DWORD dummy = 0;
        if (!started) {
            DWORD e = GetLastError();
            if (e == ERROR_PIPE_CONNECTED) return true;
            if (e != ERROR_IO_PENDING) return false;
        }
        HANDLE hs[2] = {_stop, ov.hEvent};
        DWORD w = WaitForMultipleObjects(2, hs, FALSE, timeout);
        if (w != WAIT_OBJECT_0 + 1) {
            CancelIoEx(pipe, &ov);
            GetOverlappedResult(pipe, &ov, &dummy, TRUE);
            return false;
        }
        return GetOverlappedResult(pipe, &ov, bytes ? bytes : &dummy, FALSE) != 0;
    }

    void Serve(HANDLE pipe, OVERLAPPED& ov, std::vector<char>& buf) {
        DWORD n = 0;
        ResetEvent(ov.hEvent);
        if (!Io(pipe, ov, ReadFile(pipe, buf.data(), (DWORD)buf.size(), nullptr, &ov), 5000, &n)) return;

        InsertRequest* req = new InsertRequest();
        QueryPerformanceCounter(&req->t0);
        req->text.assign(reinterpret_cast<const wchar_t*>(buf.data()), n / sizeof(wchar_t));
        req->AddRef();  // reference handed to the UI thread
        if (!PostMessageW(_hwnd, WM_WT_INSERT, 0, (LPARAM)req)) {
            req->Release();
            req->Complete(HRESULT_FROM_WIN32(GetLastError()), "PostMessage failed");
        }
        HANDLE hs[2] = {_stop, req->done};
        DWORD w = WaitForMultipleObjects(2, hs, FALSE, 3000);

        char reply[256];
        if (w == WAIT_OBJECT_0 + 1)
            StringCchPrintfA(reply, 256, "hr=0x%08lX ms=%.2f note=%s", (unsigned long)req->hr, req->ms, req->note);
        else
            StringCchPrintfA(reply, 256, "hr=0x%08lX ms=%.2f note=timeout", (unsigned long)E_PENDING, ElapsedMs(req->t0));
        req->Release();

        ResetEvent(ov.hEvent);
        if (!Io(pipe, ov, WriteFile(pipe, reply, (DWORD)strlen(reply), nullptr, &ov), 2000, nullptr)) return;
        // Wait (briefly) for the client to read and close, so the reply is not discarded.
        ResetEvent(ov.hEvent);
        Io(pipe, ov, ReadFile(pipe, buf.data(), (DWORD)buf.size(), nullptr, &ov), 1000, &n);
    }

    void PipeLoop() {
        OVERLAPPED ov{};
        ov.hEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        std::vector<char> buf(256 * 1024);
        while (WaitForSingleObject(_stop, 0) != WAIT_OBJECT_0) {
            HANDLE pipe = CreateNamedPipeW(_pipeName, PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED,
                                           PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT |
                                               PIPE_REJECT_REMOTE_CLIENTS,
                                           1, 4096, (DWORD)buf.size(), 0, nullptr);
            if (pipe == INVALID_HANDLE_VALUE) {
                WaitForSingleObject(_stop, 1000);
                continue;
            }
            ResetEvent(ov.hEvent);
            if (Io(pipe, ov, ConnectNamedPipe(pipe, &ov), INFINITE, nullptr)) Serve(pipe, ov, buf);
            DisconnectNamedPipe(pipe);
            CloseHandle(pipe);
        }
        CloseHandle(ov.hEvent);
    }

    static DWORD WINAPI PipeThread(LPVOID p) {
        TextService* ts = static_cast<TextService*>(p);
        ts->PipeLoop();
        ts->Release();
        FreeLibraryAndExitThread(g_hInst, 0);  // drops the module ref taken in ActivateEx
        return 0;
    }

    static LRESULT CALLBACK WndProc(HWND h, UINT m, WPARAM w, LPARAM l) {
        if (m == WM_WT_INSERT) {
            TextService* ts = reinterpret_cast<TextService*>(GetWindowLongPtrW(h, GWLP_USERDATA));
            InsertRequest* req = reinterpret_cast<InsertRequest*>(l);
            if (ts)
                ts->Insert(req);
            else
                Fail(req, E_UNEXPECTED, "service gone");
            req->Release();
            return 0;
        }
        return DefWindowProcW(h, m, w, l);
    }

public:
    TextService() { InterlockedIncrement(&g_cDllRef); }
    ~TextService() { InterlockedDecrement(&g_cDllRef); }

    static void RegisterWindowClass() {
        WNDCLASSEXW wc{sizeof(wc)};
        wc.lpfnWndProc = WndProc;
        wc.hInstance = g_hInst;
        wc.lpszClassName = WT_CLASS;
        RegisterClassExW(&wc);  // ERROR_CLASS_ALREADY_EXISTS is fine
    }

    // Runs on the TSF (UI) thread.
    void Insert(InsertRequest* req) {
        if (!_tm) return Fail(req, E_UNEXPECTED, "not active");
        ITfDocumentMgr* dm = nullptr;
        if (FAILED(_tm->GetFocus(&dm)) || !dm) return Fail(req, E_FAIL, "no focused document");
        ITfContext* ctx = nullptr;
        dm->GetTop(&ctx);
        dm->Release();
        if (!ctx) return Fail(req, E_FAIL, "no context");
        EditSession* es = new EditSession(ctx, req);
        HRESULT hrSession = E_FAIL;
        HRESULT hr = ctx->RequestEditSession(_cid, es, TF_ES_ASYNCDONTCARE | TF_ES_READWRITE, &hrSession);
        ctx->Release();
        if (FAILED(hr))
            es->Finish(hr, "RequestEditSession failed");
        else if (FAILED(hrSession))
            es->Finish(hrSession, "edit session refused");
        es->Release();
    }

    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) {
        if (!ppv) return E_INVALIDARG;
        if (riid == IID_IUnknown || riid == IID_ITfTextInputProcessor || riid == IID_ITfTextInputProcessorEx) {
            *ppv = static_cast<ITfTextInputProcessorEx*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() { return InterlockedIncrement(&_ref); }
    STDMETHODIMP_(ULONG) Release() {
        LONG r = InterlockedDecrement(&_ref);
        if (r == 0) delete this;
        return r;
    }

    STDMETHODIMP Activate(ITfThreadMgr* tm, TfClientId cid) { return ActivateEx(tm, cid, 0); }
    STDMETHODIMP ActivateEx(ITfThreadMgr* tm, TfClientId cid, DWORD) {
        _tm = tm;
        _tm->AddRef();
        _cid = cid;
        RegisterWindowClass();
        _hwnd = CreateWindowExW(0, WT_CLASS, L"", 0, 0, 0, 0, 0, HWND_MESSAGE, nullptr, g_hInst, nullptr);
        if (_hwnd) SetWindowLongPtrW(_hwnd, GWLP_USERDATA, (LONG_PTR)this);
        StringCchPrintfW(_pipeName, 128, L"\\\\.\\pipe\\WhisperTyperTip-%lu-%lu", GetCurrentProcessId(),
                         GetCurrentThreadId());
        _stop = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        HMODULE self = nullptr;
        GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, (LPCWSTR)&PipeThread, &self);
        AddRef();  // released by the pipe thread
        _thread = CreateThread(nullptr, 0, PipeThread, this, 0, nullptr);
        if (!_thread) {
            Release();
            FreeLibrary(self);
        }
        return S_OK;
    }
    STDMETHODIMP Deactivate() {
        if (_stop) SetEvent(_stop);
        if (_thread) {
            WaitForSingleObject(_thread, 2000);
            CloseHandle(_thread);
            _thread = nullptr;
        }
        if (_stop) {
            CloseHandle(_stop);
            _stop = nullptr;
        }
        if (_hwnd) {
            SetWindowLongPtrW(_hwnd, GWLP_USERDATA, 0);
            DestroyWindow(_hwnd);
            _hwnd = nullptr;
        }
        if (_tm) {
            _tm->Release();
            _tm = nullptr;
        }
        _cid = TF_CLIENTID_NULL;
        return S_OK;
    }
};

// ------------------------------------------------------------ class factory
class ClassFactory : public IClassFactory {
public:
    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) {
        if (!ppv) return E_INVALIDARG;
        if (riid == IID_IUnknown || riid == IID_IClassFactory) {
            *ppv = static_cast<IClassFactory*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() {
        InterlockedIncrement(&g_cDllRef);
        return 2;
    }
    STDMETHODIMP_(ULONG) Release() {
        InterlockedDecrement(&g_cDllRef);
        return 1;
    }
    STDMETHODIMP CreateInstance(IUnknown* outer, REFIID riid, void** ppv) {
        if (!ppv) return E_INVALIDARG;
        *ppv = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        TextService* ts = new (std::nothrow) TextService();
        if (!ts) return E_OUTOFMEMORY;
        HRESULT hr = ts->QueryInterface(riid, ppv);
        ts->Release();
        return hr;
    }
    STDMETHODIMP LockServer(BOOL lock) {
        if (lock)
            InterlockedIncrement(&g_cDllRef);
        else
            InterlockedDecrement(&g_cDllRef);
        return S_OK;
    }
};
static ClassFactory g_factory;

// ------------------------------------------------------------ DLL exports
BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_hInst = h;
        DisableThreadLibraryCalls(h);
    } else if (reason == DLL_PROCESS_DETACH) {
        UnregisterClassW(WT_CLASS, h);
    }
    return TRUE;
}

STDAPI DllGetClassObject(REFCLSID clsid, REFIID riid, void** ppv) {
    if (clsid != CLSID_WT) {
        if (ppv) *ppv = nullptr;
        return CLASS_E_CLASSNOTAVAILABLE;
    }
    return g_factory.QueryInterface(riid, ppv);
}

STDAPI DllCanUnloadNow() { return g_cDllRef > 0 ? S_FALSE : S_OK; }

static std::wstring ClsidKey() {
    wchar_t s[64];
    StringFromGUID2(CLSID_WT, s, 64);
    return std::wstring(L"CLSID\\") + s;
}

static HRESULT SetString(HKEY root, const std::wstring& sub, const wchar_t* name, const wchar_t* value) {
    HKEY k;
    LONG r = RegCreateKeyExW(root, sub.c_str(), 0, nullptr, 0, KEY_WRITE, nullptr, &k, nullptr);
    if (r != ERROR_SUCCESS) return HRESULT_FROM_WIN32(r);
    r = RegSetValueExW(k, name, 0, REG_SZ, (const BYTE*)value, (DWORD)((wcslen(value) + 1) * sizeof(wchar_t)));
    RegCloseKey(k);
    return HRESULT_FROM_WIN32(r);
}

struct ComInit {
    HRESULT hr;
    ComInit() : hr(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED)) {}
    ~ComInit() {
        if (SUCCEEDED(hr)) CoUninitialize();
    }
};

STDAPI DllUnregisterServer();

STDAPI DllRegisterServer() {
    ComInit com;
    wchar_t path[MAX_PATH];
    GetModuleFileNameW(g_hInst, path, MAX_PATH);
    std::wstring key = ClsidKey();
    HRESULT hr = SetString(HKEY_CLASSES_ROOT, key, nullptr, WT_DESC);
    if (SUCCEEDED(hr)) hr = SetString(HKEY_CLASSES_ROOT, key + L"\\InprocServer32", nullptr, path);
    if (SUCCEEDED(hr)) hr = SetString(HKEY_CLASSES_ROOT, key + L"\\InprocServer32", L"ThreadingModel", L"Apartment");
    if (FAILED(hr)) return SELFREG_E_CLASS;

    ITfInputProcessorProfileMgr* pm = nullptr;
    hr = CoCreateInstance(CLSID_TF_InputProcessorProfiles, nullptr, CLSCTX_INPROC_SERVER,
                          IID_ITfInputProcessorProfileMgr, (void**)&pm);
    if (SUCCEEDED(hr)) {
        hr = pm->RegisterProfile(CLSID_WT, WT_LANGID, GUID_WT_PROFILE, WT_DESC, (ULONG)wcslen(WT_DESC), path,
                                 (ULONG)wcslen(path), 0, nullptr, 0, TRUE, 0);
        pm->Release();
    }
    if (FAILED(hr)) {
        DllUnregisterServer();
        return hr;
    }
    ITfCategoryMgr* cm = nullptr;
    hr = CoCreateInstance(CLSID_TF_CategoryMgr, nullptr, CLSCTX_INPROC_SERVER, IID_ITfCategoryMgr, (void**)&cm);
    if (SUCCEEDED(hr)) {
        for (const GUID* cat : WT_CATEGORIES) {
            hr = cm->RegisterCategory(CLSID_WT, *cat, CLSID_WT);
            if (FAILED(hr)) break;
        }
        cm->Release();
    }
    if (FAILED(hr)) DllUnregisterServer();
    return hr;
}

STDAPI DllUnregisterServer() {
    ComInit com;
    ITfInputProcessorProfileMgr* pm = nullptr;
    if (SUCCEEDED(CoCreateInstance(CLSID_TF_InputProcessorProfiles, nullptr, CLSCTX_INPROC_SERVER,
                                   IID_ITfInputProcessorProfileMgr, (void**)&pm))) {
        pm->UnregisterProfile(CLSID_WT, WT_LANGID, GUID_WT_PROFILE, 0);
        pm->Release();
    }
    ITfCategoryMgr* cm = nullptr;
    if (SUCCEEDED(CoCreateInstance(CLSID_TF_CategoryMgr, nullptr, CLSCTX_INPROC_SERVER, IID_ITfCategoryMgr,
                                   (void**)&cm))) {
        for (const GUID* cat : WT_CATEGORIES) cm->UnregisterCategory(CLSID_WT, *cat, CLSID_WT);
        cm->Release();
    }
    RegDeleteTreeW(HKEY_CLASSES_ROOT, ClsidKey().c_str());
    return S_OK;
}
