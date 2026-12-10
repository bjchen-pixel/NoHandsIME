; WhisperTyper Windows installer (Inno Setup 6). Build with build.bat.
; Ships the source + uv.exe; setup.bat then downloads Python 3.12 and the packages
; into the install folder (needs internet). Per-user install; one UAC prompt registers the
; TSF text service (system input method that types the text), another only if VC++ is too old.
; No API key is bundled: each user sets their own from the tray menu.

#define AppVersion "1.4.0"
#ifndef UvExe
  #error Build with build.bat (it passes the uv.exe path).
#endif
#ifndef TipDll
  #error Build with build.bat (it builds the TSF text service DLL).
#endif
; The DLL name carries the version: a DLL loaded in running apps is locked, so an upgrade
; installs beside the old file, registers the new one and deletes the old one when it can.
#define TipName "WhisperTyperTip-" + AppVersion + ".dll"

[Setup]
AppId={{8131DAF7-6E67-4144-8D53-94D87082F8D2}
AppName=WhisperTyper
AppVersion={#AppVersion}
AppVerName=WhisperTyper 語音輸入 {#AppVersion}
AppPublisher=NoHandsIME
AppPublisherURL=https://github.com/bjchen-pixel/NoHandsIME
DefaultDirName={localappdata}\Programs\WhisperTyper
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=WhisperTyper-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
AppMutex=Local\WhisperTyper.SingleInstance
SetupIconFile=build\WhisperTyper.ico
UninstallDisplayIcon={app}\windows\WhisperTyper.ico
UninstallDisplayName=WhisperTyper 語音輸入

[Languages]
Name: "cht"; MessagesFile: "ChineseTraditional.isl"

[Tasks]
Name: "autostart"; Description: "開機時自動啟動 WhisperTyper"
Name: "desktopicon"; Description: "建立桌面捷徑"; Flags: unchecked

[Files]
; Repo-root shared modules the Windows app imports (whispertyper_win puts {app} on sys.path;
; pipeline.py is loaded by file path). Keep in step with the imports when adding shared code.
Source: "..\..\text_processing.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\pipeline.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\cloud_asr.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\cloud_polish.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\delivery_policy.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\key_rejection.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\providers.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\speech_gate.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\translation.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\vocabulary.py"; DestDir: "{app}"; Flags: ignoreversion
; License files exist only at the root of the public repo (NoHandsIME); the private repo keeps
; them under public/. Build the installer from the public repo so GPL terms ship with it.
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\ADDITIONAL-TERMS.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\CREDITS.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\WhisperTyper.pyw"; DestDir: "{app}\windows"; Flags: ignoreversion
Source: "..\start.bat"; DestDir: "{app}\windows"; Flags: ignoreversion
Source: "..\setup.bat"; DestDir: "{app}\windows"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}\windows"; Flags: ignoreversion
Source: "..\requirements-gpu.txt"; DestDir: "{app}\windows"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}\windows"; Flags: ignoreversion
Source: "..\whispertyper_win\*.py"; DestDir: "{app}\windows\whispertyper_win"; Flags: ignoreversion
Source: "{#UvExe}"; DestDir: "{app}\windows"; DestName: "uv.exe"; Flags: ignoreversion
Source: "build\WhisperTyper.ico"; DestDir: "{app}\windows"; Flags: ignoreversion
Source: "{#TipDll}"; DestDir: "{app}\windows\tsf"; DestName: "{#TipName}"; Flags: ignoreversion
; Microsoft Visual C++ 2015-2022 Redistributable (x64), downloaded and signature-checked by build.bat.
; Current ctranslate2/onnxruntime wheels crash (access violation in MSVCP140.dll) on runtimes older
; than 14.40, so it is installed only when the system copy is older (one UAC prompt).
Source: "build\vc_redist.x64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: VCRedistNeeded

[Icons]
Name: "{autoprograms}\WhisperTyper"; Filename: "{app}\windows\start.bat"; WorkingDir: "{app}\windows"; IconFilename: "{app}\windows\WhisperTyper.ico"; Comment: "按右 Alt 語音輸入"; Flags: runminimized
Name: "{autodesktop}\WhisperTyper"; Filename: "{app}\windows\start.bat"; WorkingDir: "{app}\windows"; IconFilename: "{app}\windows\WhisperTyper.ico"; Comment: "按右 Alt 語音輸入"; Flags: runminimized; Tasks: desktopicon

[Registry]
; Autostart value is written in [Code] (needs the downloaded Python's path); remove it on uninstall.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "WhisperTyper"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\windows\start.bat"; WorkingDir: "{app}\windows"; Description: "立即啟動 WhisperTyper"; Flags: postinstall nowait runminimized skipifsilent; Check: SetupSucceeded

[InstallDelete]
; Files removed from the app in later versions (an upgrade leaves old files behind otherwise).
Type: files; Name: "{app}\windows\whispertyper_win\output_policy.py"

[UninstallDelete]
; Downloaded Python, packages, cache: everything setup.bat created under {app}.
Type: filesandordirs; Name: "{app}"

[Code]
var
  SetupOk: Boolean;

function SetupSucceeded: Boolean;
begin
  Result := SetupOk;
end;

{ The base interpreter folder recorded in .venv\pyvenv.cfg ("home = ..."). }
function VenvPythonHome: String;
var
  Lines: TArrayOfString;
  I: Integer;
  Line: String;
begin
  Result := '';
  if LoadStringsFromFile(ExpandConstant('{app}\windows\.venv\pyvenv.cfg'), Lines) then
    for I := 0 to GetArrayLength(Lines) - 1 do
    begin
      Line := Trim(Lines[I]);
      if (Pos('home', Line) = 1) and (Pos('=', Line) > 0) then
      begin
        Result := Trim(Copy(Line, Pos('=', Line) + 1, MaxInt));
        Exit;
      end;
    end;
end;

function TipPath: String;
begin
  Result := ExpandConstant('{app}\windows\tsf\{#TipName}');
end;

{ regsvr32 needs administrator rights (TSF registration is machine-wide): one UAC prompt. }
function RunRegsvr32(const Args: String): Boolean;
var
  ResultCode: Integer;
begin
  Result := ShellExec('runas', ExpandConstant('{sys}\regsvr32.exe'), Args, '', SW_HIDE,
                      ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
end;

{ Old versions of the DLL: deleted now if no app has them loaded, otherwise on a later install. }
procedure DeleteOldTips;
var
  FindRec: TFindRec;
  Dir: String;
begin
  Dir := ExpandConstant('{app}\windows\tsf\');
  if FindFirst(Dir + 'WhisperTyperTip-*.dll', FindRec) then
  try
    repeat
      if CompareText(FindRec.Name, '{#TipName}') <> 0 then
        DeleteFile(Dir + FindRec.Name);
    until not FindNext(FindRec);
  finally
    FindClose(FindRec);
  end;
end;

procedure RegisterTip;
begin
  WizardForm.StatusLabel.Caption := '正在註冊 WhisperTyper 輸入法（會詢問系統管理員權限）……';
  if RunRegsvr32('/s "' + TipPath + '"') then
  begin
    DeleteOldTips;
    Exit;
  end;
  MsgBox('WhisperTyper 輸入法沒有註冊成功。' + #13#10 +
    '語音輸入仍可使用，但文字不會自動打進輸入框，而是放在剪貼簿並跳出視窗，需要手動按 Ctrl+V。' + #13#10 +
    '要自動輸入，請重新執行這個安裝程式，並在詢問系統管理員權限時按「是」。', mbInformation, MB_OK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { Unregister before the files go. Apps that already loaded the DLL keep it until they close. }
  if (CurUninstallStep = usUninstall) and FileExists(TipPath) then
    RunRegsvr32('/s /u "' + TipPath + '"');
end;

{ True when System32's VC++ runtime is missing or older than 14.40. }
function RuntimeTooOld(const FileName: String): Boolean;
var
  MS, LS: Cardinal;
begin
  Result := not GetVersionNumbers(ExpandConstant('{sys}\' + FileName), MS, LS) or (MS < ((14 shl 16) or 40));
end;

function VCRedistNeeded: Boolean;
begin
  Result := RuntimeTooOld('msvcp140.dll') or RuntimeTooOld('vcruntime140.dll');
end;

procedure InstallVCRedist;
var
  ResultCode: Integer;
begin
  if not VCRedistNeeded then
    Exit;
  WizardForm.StatusLabel.Caption := '正在更新 Microsoft Visual C++ 執行階段（會詢問系統管理員權限）……';
  { 0 = installed, 1638 = a newer one is already there, 3010 = installed, reboot pending. }
  if ShellExec('runas', ExpandConstant('{tmp}\vc_redist.x64.exe'), '/install /quiet /norestart', '',
               SW_SHOW, ewWaitUntilTerminated, ResultCode)
     and ((ResultCode = 0) or (ResultCode = 1638) or (ResultCode = 3010)) then
    Exit;
  MsgBox('Microsoft Visual C++ 執行階段沒有更新成功（代碼 ' + IntToStr(ResultCode) + '）。' + #13#10 +
    '這台電腦的版本太舊，語音辨識可能一啟動就關閉。' + #13#10 +
    '請到 https://aka.ms/vs/17/release/vc_redist.x64.exe 下載安裝後，再開啟 WhisperTyper。',
    mbError, MB_OK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Home: String;
begin
  if CurStep <> ssPostInstall then
    Exit;
  InstallVCRedist;
  RegisterTip;
  WizardForm.StatusLabel.Caption := '正在下載並安裝語音辨識元件（需要網路，約數分鐘；有 NVIDIA 顯示卡會多下載約 2 GB）……';
  SetupOk := Exec(ExpandConstant('{cmd}'),
    '/c ""' + ExpandConstant('{app}\windows\setup.bat') + '" /installer"',
    ExpandConstant('{app}\windows'), SW_SHOW, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
  if not SetupOk then
  begin
    MsgBox('語音辨識元件安裝失敗（代碼 ' + IntToStr(ResultCode) + '）。' + #13#10 +
      '請確認網路連線後，重新執行這個安裝程式。', mbError, MB_OK);
    Exit;
  end;
  if WizardIsTaskSelected('autostart') then
  begin
    Home := VenvPythonHome;
    { Same command the tray menu writes (app._launch_command), so its checkbox shows as on. }
    if Home <> '' then
      RegWriteStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'WhisperTyper',
        '"' + AddBackslash(Home) + 'pythonw.exe" "' + ExpandConstant('{app}\windows\WhisperTyper.pyw') + '"');
  end;
end;
