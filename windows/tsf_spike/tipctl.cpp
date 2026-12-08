// tipctl: list / read / switch the session's TSF input profile (spike helper).
//   tipctl list                      all zh-TW profiles, marking the active keyboard one
//   tipctl active                    "<clsid> <profile>" of the active keyboard profile
//   tipctl activate <clsid> <profile>  switch every thread in this session to that profile
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <msctf.h>
#include <stdio.h>

static const LANGID LANG = 0x0404;

static void PrintGuid(const GUID& g) {
    wchar_t s[64];
    StringFromGUID2(g, s, 64);
    wprintf(L"%s", s);
}

int wmain(int argc, wchar_t** argv) {
    if (argc < 2) {
        fwprintf(stderr, L"usage: tipctl list | active | activate <clsid> <profile>\n");
        return 2;
    }
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    ITfInputProcessorProfileMgr* pm = nullptr;
    HRESULT hr = CoCreateInstance(CLSID_TF_InputProcessorProfiles, nullptr, CLSCTX_INPROC_SERVER,
                                  IID_ITfInputProcessorProfileMgr, (void**)&pm);
    if (FAILED(hr)) {
        fwprintf(stderr, L"profile manager: 0x%08lX\n", hr);
        return 1;
    }
    int rc = 0;
    if (!wcscmp(argv[1], L"list")) {
        IEnumTfInputProcessorProfiles* e = nullptr;
        if (SUCCEEDED(pm->EnumProfiles(LANG, &e)) && e) {
            TF_INPUTPROCESSORPROFILE p;
            ULONG n;
            while (e->Next(1, &p, &n) == S_OK && n == 1) {
                wprintf(L"%s%s type=%lu clsid=", (p.dwFlags & TF_IPP_FLAG_ACTIVE) ? L"* " : L"  ",
                        (p.dwFlags & TF_IPP_FLAG_ENABLED) ? L"enabled " : L"disabled", p.dwProfileType);
                PrintGuid(p.clsid);
                wprintf(L" profile=");
                PrintGuid(p.guidProfile);
                wprintf(L" cat=");
                PrintGuid(p.catid);
                wprintf(L" hkl=%p\n", p.hkl);
            }
            e->Release();
        }
    } else if (!wcscmp(argv[1], L"active")) {
        TF_INPUTPROCESSORPROFILE p{};
        hr = pm->GetActiveProfile(GUID_TFCAT_TIP_KEYBOARD, &p);
        if (FAILED(hr)) {
            fwprintf(stderr, L"GetActiveProfile: 0x%08lX\n", hr);
            rc = 1;
        } else {
            PrintGuid(p.clsid);
            wprintf(L" ");
            PrintGuid(p.guidProfile);
            wprintf(L"\n");
        }
    } else if (!wcscmp(argv[1], L"activate") && argc >= 4) {
        CLSID clsid;
        GUID profile;
        if (FAILED(CLSIDFromString(argv[2], &clsid)) || FAILED(CLSIDFromString(argv[3], &profile))) {
            fwprintf(stderr, L"bad guid\n");
            rc = 2;
        } else {
            hr = pm->ActivateProfile(TF_PROFILETYPE_INPUTPROCESSOR, LANG, clsid, profile, nullptr,
                                     TF_IPPMF_FORSESSION | TF_IPPMF_DONTCARECURRENTINPUTLANGUAGE);
            wprintf(L"activate: 0x%08lX\n", hr);
            rc = FAILED(hr) ? 1 : 0;
        }
    } else {
        fwprintf(stderr, L"unknown command\n");
        rc = 2;
    }
    pm->Release();
    CoUninitialize();
    return rc;
}
