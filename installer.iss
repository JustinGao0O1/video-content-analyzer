#define MyAppName "观析"
#define MyAppVersion "1.6.3"
#define MyAppPublisher "观析"
#define MyAppExeName "启动.bat"
#define SourceDir "D:\高\观析多账户版"

[Setup]
AppId={{6E8F4BC3-2F1A-4A93-9C2B-71E64A16C821}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\Guanxi
UsePreviousAppDir=yes
UsePreviousGroup=yes
DefaultGroupName={#MyAppName}
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=D:\高
OutputBaseFilename=观析-安装包-{#MyAppVersion}
SetupIconFile={#SourceDir}\docs\guanxi.ico
UninstallDisplayIcon={app}\docs\guanxi.ico
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
AllowNoIcons=yes
CloseApplications=yes
RestartApplications=no
VersionInfoVersion=1.6.3.0
VersionInfoDescription=观析 · 双平台视频内容分析（双账户）
VersionInfoProductName={#MyAppName}
VersionInfoCompany={#MyAppPublisher}
SetupLogging=yes

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__\*,*.pyc"

[Icons]
Name: "{group}\观析"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\start_app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\docs\guanxi.ico"
Name: "{group}\账户信息"; Filename: "{app}\账户信息.txt"
Name: "{group}\使用说明"; Filename: "{app}\使用说明.txt"
Name: "{group}\停止观析"; Filename: "{app}\停止.bat"; WorkingDir: "{app}"; IconFilename: "{app}\docs\guanxi.ico"
Name: "{autodesktop}\观析"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\start_app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\docs\guanxi.ico"
Name: "{userstartup}\观析"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\start_app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\docs\guanxi.ico"

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\start_app.py"""; WorkingDir: "{app}"; Description: "启动观析"; Flags: postinstall nowait skipifsilent
Filename: "{app}\账户信息.txt"; Description: "查看初始账户和密码"; Flags: postinstall shellexec unchecked

[UninstallRun]
Filename: "{app}\停止静默.bat"; WorkingDir: "{app}"; Flags: runhidden skipifdoesntexist; RunOnceId: "StopGuanxi"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
procedure DeleteZipsInDir(const Dir: String);
var
  FindRec: TFindRec;
begin
  if not DirExists(Dir) then
    Exit;
  if FindFirst(Dir + '\观析-安装包*.zip', FindRec) then
  begin
    try
      repeat
        DeleteFile(Dir + '\' + FindRec.Name);
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    DeleteZipsInDir(ExpandConstant('{userdesktop}'));
    DeleteZipsInDir(ExpandConstant('{%USERPROFILE}\Downloads'));
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  OldUninstaller: String;
begin
  if FileExists(ExpandConstant('{app}\停止静默.bat')) then
  begin
    Exec('cmd.exe', '/c ""' + ExpandConstant('{app}\停止静默.bat') + '""',
      ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(1200);
  end;

  OldUninstaller := ExpandConstant('{app}\unins000.exe');
  if FileExists(OldUninstaller) then
  begin
    Exec(OldUninstaller, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART',
      ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(1500);
  end;

  if DirExists(ExpandConstant('{app}')) then
    DelTree(ExpandConstant('{app}'), True, True, True);

  DelTree(ExpandConstant('{localappdata}\Guanxi\webview\EBWebView\Default\Cache'), True, True, True);
  DelTree(ExpandConstant('{localappdata}\Guanxi\webview\EBWebView\Default\Code Cache'), True, True, True);
  DelTree(ExpandConstant('{localappdata}\Guanxi\webview\EBWebView\Default\GPUCache'), True, True, True);
  DelTree(ExpandConstant('{localappdata}\Guanxi\webview\EBWebView\Default\Service Worker\CacheStorage'), True, True, True);
  DelTree(ExpandConstant('{localappdata}\Guanxi\logs'), True, True, True);

  Result := '';
end;
