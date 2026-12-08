; WhisperTyper Windows installer (Inno Setup 6). Build with build.bat.
; Ships the source + uv.exe; setup.bat then downloads Python 3.12 and the packages
; into the install folder (needs internet). Per-user install, no admin rights.
; No API key is bundled: each user sets their own from the tray menu.

#define AppVersion "1.1.0"
#ifndef UvExe
  #error Build with build.bat (it passes the uv.exe path).
#endif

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

[Icons]
Name: "{autoprograms}\WhisperTyper"; Filename: "{app}\windows\start.bat"; WorkingDir: "{app}\windows"; IconFilename: "{app}\windows\WhisperTyper.ico"; Comment: "按右 Alt 語音輸入"; Flags: runminimized
Name: "{autodesktop}\WhisperTyper"; Filename: "{app}\windows\start.bat"; WorkingDir: "{app}\windows"; IconFilename: "{app}\windows\WhisperTyper.ico"; Comment: "按右 Alt 語音輸入"; Flags: runminimized; Tasks: desktopicon

[Registry]
; Autostart value is written in [Code] (needs the downloaded Python's path); remove it on uninstall.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "WhisperTyper"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\windows\start.bat"; WorkingDir: "{app}\windows"; Description: "立即啟動 WhisperTyper"; Flags: postinstall nowait runminimized skipifsilent; Check: SetupSucceeded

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

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Home: String;
begin
  if CurStep <> ssPostInstall then
    Exit;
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
