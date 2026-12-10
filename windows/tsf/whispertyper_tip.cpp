// WhisperTyper TSF text service: the system-input-method path for Windows.
//
// Registered as a speech-category text service, so TSF loads it next to the
// user's keyboard IME in every TSF thread without switching input methods.
//
// Protocol (client: windows/whispertyper_win/tsf_client.py)
//   Each TSF thread that activates the service opens one named pipe
//     \\.\pipe\WhisperTyperTip-<pid>-<tid>
//   The client writes one message of UTF-16LE text (no terminating NUL); the
//   service inserts it at the selection of the thread's focused document via a
//   TSF edit session and replies with one ASCII line:
//     hr=0x%08X ms=%.2f note=<token>
//   token: inserted | password | no_focus | not_active | timeout | error
//   - password: the focused field's input scope says password, PIN or private; nothing inserted.
//   - timeout:  the edit session did not finish in time; it may still run later.
//
// Security
//   - The pipe only accepts local clients running as the same user.
//   - In an elevated process the pipe carries a high integrity label, so a
//     non-elevated client is refused (access denied) and falls back.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <msctf.h>
#include <InputScope.h>
#include <olectl.h>
#include <sddl.h>
#include <stdarg.h>
#include <strsafe.h>
#include <string>
#include <vector>

// {f457ed4c-3091-41c9-8a4f-f04c15c38ef5}
static const CLSID CLSID_WT = {0xf457ed4c, 0x3091, 0x41c9, {0x8a, 0x4f, 0xf0, 0x4c, 0x15, 0xc3, 0x8e, 0xf5}};
// {7a6f6ccc-481d-4735-b0c9-d0035eace903}
static const GUID GUID_WT_PROFILE = {0x7a6f6ccc, 0x481d, 0x4735, {0xb0, 0xc9, 0xd0, 0x03, 0x5e, 0xac, 0xe9, 0x03}};
static const wchar_t WT_DESC[] = L"WhisperTyper 語音輸入";
static const wchar_t WT_CLASS[] = L"WhisperTyperTipWnd";
static const GUID* const WT_CATEGORIES[] = {
    &GUID_TFCAT_TIP_SPEECH, &GUID_TFCAT_TIPCAP_IMMERSIVESUPPORT, &GUID_TFCAT_TIPCAP_SYSTRAYSUPPORT};
// A text service profile belongs to a language; register under the languages the
// app ships in so the service is loaded whichever of them the user types in.
static const LANGID WT_LANGIDS[] = {
    MAKELANGID(LANG_CHINESE, SUBLANG_CHINESE_TRADITIONAL),  // 0x0404
    MAKELANGID(LANG_CHINESE, SUBLANG_CHINESE_SIMPLIFIED),   // 0x0804
    MAKELANGID(LANG_CHINESE, SUBLANG_CHINESE_HONGKONG),     // 0x0c04
    MAKELANGID(LANG_ENGLISH, SUBLANG_ENGLISH_US),           // 0x0409
    MAKELANGID(LANG_JAPANESE, SUBLANG_DEFAULT),             // 0x0411
    MAKELANGID(LANG_KOREAN, SUBLANG_DEFAULT),               // 0x0412
};

// GUID_PROP_INPUTSCOPE is declared in msctf.h but not exported by uuid.lib.
static const GUID WT_PROP_INPUTSCOPE = {0x1713dd5a, 0x68e7, 0x4a5b, {0x9a, 0xf6, 0x59, 0x2a, 0x59, 0x5c, 0x77, 0x8d}};

static const UINT WM_WT_INSERT = WM_APP + 1;
static const DWORD PIPE_BUFFER = 256 * 1024;  // client caps text at 100,000 UTF-16 units
static const DWORD INSERT_TIMEOUT_MS = 3000;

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
    const char* note = "error";
    LARGE_INTEGER t0{};
    LONG ref = 1;
    void AddRef() { InterlockedIncrement(&ref); }
    void Release() {
        if (InterlockedDecrement(&ref) == 0) {
            CloseHandle(done);
            delete this;
        }
    }
    void Complete(HRESULT result, const char* token) {
        hr = result;
        note = token;
        ms = ElapsedMs(t0);
        SetEvent(done);
    }
};

// Chrome reports IS_PRIVATE (61) alone for <input type=password> and for every
// field in an incognito window (2026-12-10); both are refused (decided that day).
static bool IsSecretScope(InputScope s) {
    return s == IS_PASSWORD || s == IS_PRIVATE || s == IS_NUMERIC_PASSWORD || s == IS_NUMERIC_PIN || s == IS_ALPHANUMERIC_PIN ||
           s == IS_ALPHANUMERIC_PIN_SET;
}

#ifdef WT_DEBUG
// Debug builds append diagnostics to %TEMP%\WhisperTyperTip-debug.log (never the inserted text).
static void Dbg(const char* fmt, ...) {
    char line[512];
    va_list ap;
    va_start(ap, fmt);
    StringCchVPrintfA(line, ARRAYSIZE(line), fmt, ap);
    va_end(ap);
    wchar_t path[MAX_PATH];
    if (!GetTempPathW(MAX_PATH, path) || FAILED(StringCchCatW(path, MAX_PATH, L"WhisperTyperTip-debug.log"))) return;
    HANDLE f = CreateFileW(path, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_ALWAYS, 0, nullptr);
    if (f == INVALID_HANDLE_VALUE) return;
    char out[600];
    StringCchPrintfA(out, ARRAYSIZE(out), "pid=%lu tid=%lu %s\r\n", GetCurrentProcessId(), GetCurrentThreadId(), line);
    DWORD n;
    WriteFile(f, out, (DWORD)strlen(out), &n, nullptr);
    CloseHandle(f);
}
#else
static void Dbg(const char*, ...) {}
#endif

// Reads the input scopes a property reports at `range`; true when one marks a password or PIN.
static bool ScopeIsSecret(TfEditCookie ec, ITfReadOnlyProperty* prop, ITfRange* range, const char* tag) {
    bool secret = false;
    VARIANT v;
    VariantInit(&v);
    HRESULT hr = prop->GetValue(ec, range, &v);
    Dbg("%s GetValue hr=0x%08lX vt=%d", tag, (unsigned long)hr, (int)v.vt);
    if (SUCCEEDED(hr) && v.vt == VT_UNKNOWN && v.punkVal) {
        ITfInputScope* is = nullptr;
        if (SUCCEEDED(v.punkVal->QueryInterface(IID_ITfInputScope, (void**)&is)) && is) {
            InputScope* scopes = nullptr;
            UINT count = 0;
            if (SUCCEEDED(is->GetInputScopes(&scopes, &count)) && scopes) {
                for (UINT i = 0; i < count; ++i) {
                    Dbg("%s scope[%u]=%d", tag, i, (int)scopes[i]);
                    secret = secret || IsSecretScope(scopes[i]);
                }
                CoTaskMemFree(scopes);
            }
            is->Release();
        }
    }
    VariantClear(&v);
    return secret;
}

// True when the input scope at `range` marks a password or PIN field.
static bool IsPasswordField(TfEditCookie ec, ITfContext* ctx, ITfRange* range) {
    bool secret = false;
    BOOL empty = FALSE;
    range->IsEmpty(ec, &empty);
    Dbg("selection empty=%d", (int)empty);
    ITfReadOnlyProperty* app = nullptr;
    HRESULT hr = ctx->GetAppProperty(WT_PROP_INPUTSCOPE, &app);
    Dbg("GetAppProperty hr=0x%08lX prop=%p", (unsigned long)hr, (void*)app);
    if (SUCCEEDED(hr) && app) {
        secret = ScopeIsSecret(ec, app, range, "app");
        app->Release();
    }
    if (!secret) {
        ITfProperty* p = nullptr;
        hr = ctx->GetProperty(WT_PROP_INPUTSCOPE, &p);
        Dbg("GetProperty hr=0x%08lX prop=%p", (unsigned long)hr, (void*)p);
        if (SUCCEEDED(hr) && p) {
            secret = ScopeIsSecret(ec, p, range, "prop");
            p->Release();
        }
    }
    Dbg("secret=%d", (int)secret);
    return secret;
}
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
        Finish(E_ABORT, "error");  // the session never ran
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
        TF_SELECTION sel{};
        ULONG fetched = 0;
        if (SUCCEEDED(_ctx->GetSelection(ec, TF_DEFAULT_SELECTION, 1, &sel, &fetched)) && fetched && sel.range) {
            bool secret = IsPasswordField(ec, _ctx, sel.range);
            sel.range->Release();
            if (secret) {
                Finish(S_FALSE, "password");
                return S_OK;
            }
        }
        ITfInsertAtSelection* ias = nullptr;
        HRESULT hr = _ctx->QueryInterface(IID_ITfInsertAtSelection, (void**)&ias);
        if (FAILED(hr) || !ias) {
            Finish(FAILED(hr) ? hr : E_NOINTERFACE, "error");
            return hr;
        }
        ITfRange* range = nullptr;
        hr = ias->InsertTextAtSelection(ec, 0, _req->text.c_str(), (LONG)_req->text.size(), &range);
        ias->Release();
        if (SUCCEEDED(hr) && range) {
            range->Collapse(ec, TF_ANCHOR_END);
            TF_SELECTION after{};
            after.range = range;
            after.style.ase = TF_AE_NONE;
            after.style.fInterimChar = FALSE;
            _ctx->SetSelection(ec, 1, &after);
            range->Release();
        }
        Finish(hr, SUCCEEDED(hr) ? "inserted" : "error");
        return hr;
    }
};

// ------------------------------------------------------------ pipe security
// Same-user DACL; in an elevated process also a high mandatory label (no
// read/write/execute up), so only clients at high integrity can connect.
static PSECURITY_DESCRIPTOR CreatePipeSecurity() {
    HANDLE token = nullptr;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) return nullptr;
    PSECURITY_DESCRIPTOR sd = nullptr;
    BYTE userBuf[256];
    DWORD size = 0;
    TOKEN_ELEVATION elevation{};
    LPWSTR sid = nullptr;
    if (GetTokenInformation(token, TokenUser, userBuf, sizeof(userBuf), &size) &&
        GetTokenInformation(token, TokenElevation, &elevation, sizeof(elevation), &size) &&
        ConvertSidToStringSidW(reinterpret_cast<TOKEN_USER*>(userBuf)->User.Sid, &sid)) {
        std::wstring sddl = L"D:P(A;;GA;;;" + std::wstring(sid) + L")";
        if (elevation.TokenIsElevated) sddl += L"S:(ML;;NWNRNX;;;HI)";
        if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl.c_str(), SDDL_REVISION_1, &sd, nullptr))
            sd = nullptr;
        LocalFree(sid);
    }
    CloseHandle(token);
    return sd;
}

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

    void Reply(HANDLE pipe, OVERLAPPED& ov, std::vector<char>& buf, HRESULT hr, double ms, const char* note) {
        char reply[128];
        StringCchPrintfA(reply, ARRAYSIZE(reply), "hr=0x%08lX ms=%.2f note=%s", (unsigned long)hr, ms, note);
        ResetEvent(ov.hEvent);
        if (!Io(pipe, ov, WriteFile(pipe, reply, (DWORD)strlen(reply), nullptr, &ov), 2000, nullptr)) return;
        // Wait (briefly) for the client to read and close, so the reply is not discarded.
        DWORD n = 0;
        ResetEvent(ov.hEvent);
        Io(pipe, ov, ReadFile(pipe, buf.data(), (DWORD)buf.size(), nullptr, &ov), 1000, &n);
    }

    void Serve(HANDLE pipe, OVERLAPPED& ov, std::vector<char>& buf) {
        DWORD n = 0;
        ResetEvent(ov.hEvent);
        // A message larger than the buffer fails here (ERROR_MORE_DATA) and gets no reply.
        if (!Io(pipe, ov, ReadFile(pipe, buf.data(), (DWORD)buf.size(), nullptr, &ov), 5000, &n)) return;
        if (n == 0 || n % sizeof(wchar_t)) return Reply(pipe, ov, buf, E_INVALIDARG, 0, "error");

        InsertRequest* req = new InsertRequest();
        QueryPerformanceCounter(&req->t0);
        req->text.assign(reinterpret_cast<const wchar_t*>(buf.data()), n / sizeof(wchar_t));
        req->AddRef();  // reference handed to the UI thread
        if (!PostMessageW(_hwnd, WM_WT_INSERT, 0, (LPARAM)req)) {
            req->Release();
            req->Complete(HRESULT_FROM_WIN32(GetLastError()), "not_active");
        }
        HANDLE hs[2] = {_stop, req->done};
        DWORD w = WaitForMultipleObjects(2, hs, FALSE, INSERT_TIMEOUT_MS);
        if (w == WAIT_OBJECT_0 + 1)
            Reply(pipe, ov, buf, req->hr, req->ms, req->note);
        else
            Reply(pipe, ov, buf, E_PENDING, ElapsedMs(req->t0), "timeout");
        req->Release();
    }

    void PipeLoop() {
        OVERLAPPED ov{};
        ov.hEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        std::vector<char> buf(PIPE_BUFFER);
        PSECURITY_DESCRIPTOR sd = CreatePipeSecurity();
        SECURITY_ATTRIBUTES sa{sizeof(sa), sd, FALSE};
        bool first = true;
        // Without a security descriptor we do not open the pipe at all (the client falls back).
        while (sd && WaitForSingleObject(_stop, 0) != WAIT_OBJECT_0) {
            DWORD mode = PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | (first ? FILE_FLAG_FIRST_PIPE_INSTANCE : 0);
            HANDLE pipe = CreateNamedPipeW(_pipeName, mode,
                                           PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT |
                                               PIPE_REJECT_REMOTE_CLIENTS,
                                           1, 4096, PIPE_BUFFER, 0, &sa);
            if (pipe == INVALID_HANDLE_VALUE) {
                WaitForSingleObject(_stop, 1000);
                continue;
            }
            first = false;
            ResetEvent(ov.hEvent);
            if (Io(pipe, ov, ConnectNamedPipe(pipe, &ov), INFINITE, nullptr)) Serve(pipe, ov, buf);
            DisconnectNamedPipe(pipe);
            CloseHandle(pipe);
        }
        if (sd) LocalFree(sd);
        CloseHandle(ov.hEvent);
    }

    static DWORD WINAPI PipeThread(LPVOID p) {
        TextService* ts = static_cast<TextService*>(p);
        ts->PipeLoop();
        ts->Release();
        FreeLibraryAndExitThread(g_hInst, 0);  // drops the module ref taken in ActivateEx; never returns
    }

    static LRESULT CALLBACK WndProc(HWND h, UINT m, WPARAM w, LPARAM l) {
        if (m == WM_WT_INSERT) {
            TextService* ts = reinterpret_cast<TextService*>(GetWindowLongPtrW(h, GWLP_USERDATA));
            InsertRequest* req = reinterpret_cast<InsertRequest*>(l);
            if (ts)
                ts->Insert(req);
            else
                Fail(req, E_UNEXPECTED, "not_active");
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
        if (!_tm) return Fail(req, E_UNEXPECTED, "not_active");
        ITfDocumentMgr* dm = nullptr;
        if (FAILED(_tm->GetFocus(&dm)) || !dm) return Fail(req, E_FAIL, "no_focus");
        ITfContext* ctx = nullptr;
        dm->GetTop(&ctx);
        dm->Release();
        if (!ctx) return Fail(req, E_FAIL, "no_focus");
        EditSession* es = new EditSession(ctx, req);
        HRESULT hrSession = E_FAIL;
        HRESULT hr = ctx->RequestEditSession(_cid, es, TF_ES_ASYNCDONTCARE | TF_ES_READWRITE, &hrSession);
        ctx->Release();
        if (FAILED(hr) || FAILED(hrSession)) es->Finish(FAILED(hr) ? hr : hrSession, "error");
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
        StringCchPrintfW(_pipeName, ARRAYSIZE(_pipeName), L"\\\\.\\pipe\\WhisperTyperTip-%lu-%lu",
                         GetCurrentProcessId(), GetCurrentThreadId());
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
        for (LANGID lang : WT_LANGIDS) {
            hr = pm->RegisterProfile(CLSID_WT, lang, GUID_WT_PROFILE, WT_DESC, (ULONG)wcslen(WT_DESC), path,
                                     (ULONG)wcslen(path), 0, nullptr, 0, TRUE, 0);
            if (FAILED(hr)) break;
        }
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
        for (LANGID lang : WT_LANGIDS) pm->UnregisterProfile(CLSID_WT, lang, GUID_WT_PROFILE, 0);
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
