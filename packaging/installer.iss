; Trình cài ChessCoach (Inno Setup 6). packaging\build.ps1 gọi ISCC với /DAppVersion=<x.y.z>.
; Cài cho riêng người dùng (không cần Admin) vào %LOCALAPPDATA%\Programs\ChessCoach.
; Dữ liệu người dùng (%LOCALAPPDATA%\ChessCoach) không bao giờ bị trình cài/gỡ đụng tới.
; Cập nhật trong app chạy file này với /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS.

#ifndef AppVersion
  #error "Thiếu /DAppVersion=x.y.z"
#endif

#define AppName "ChessCoach"
#define AppExe "ChessCoach.exe"
#define AppRepo "https://github.com/WilliamDang257/chessy-coach"

[Setup]
; AppId cố định: đổi giá trị này thì Windows coi là một app khác (bản cũ không được cài đè).
AppId={{6F2C5B1E-3A7D-4C8E-9B21-5D4E7A0C9F13}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=WilliamDang257
AppPublisherURL={#AppRepo}
AppSupportURL={#AppRepo}/issues
AppUpdatesURL={#AppRepo}/releases
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\{#AppName}
DisableDirPage=auto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
SetupIconFile=chesscoach.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=..\dist
OutputBaseFilename=ChessCoach-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; App (và chesscoach-mcp.exe do Claude Desktop chạy) đang mở thì đóng hẳn để thay file.
CloseApplications=force
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Bỏ file cũ của bản trước (thư viện đã đổi tên/phiên bản). config.toml tuỳ chỉnh được giữ lại ở [Code].
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\ChessCoach\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
; Không có skipifsilent: cập nhật im lặng xong thì mở lại app.
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall

[Code]
const
  WebView2Key = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2Url = 'https://developer.microsoft.com/microsoft-edge/webview2/';

var
  FilesTouched, Installed: Boolean;

function HasWebView2(): Boolean;
var
  Version: String;
begin
  Result :=
    (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0'))
    or (RegQueryStringValue(HKLM, WebView2Key, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0'))
    or (RegQueryStringValue(HKCU, WebView2Key, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0'));
end;

function InitializeSetup(): Boolean;
var
  ErrorCode: Integer;
begin
  Result := True;
  if (not WizardSilent) and (not HasWebView2()) then
    if MsgBox('ChessCoach needs the Microsoft Edge WebView2 Runtime, which was not found on this computer.' + #13#10#13#10 +
              'Open the download page now? (Install "Evergreen Bootstrapper", then run ChessCoach.)',
              mbConfirmation, MB_YESNO) = IDYES then
      ShellExec('open', WebView2Url, '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Custom, Kept: String;
begin
  if CurStep = ssInstall then
    FilesTouched := True;
  if CurStep = ssPostInstall then
    Installed := True;
  Custom := ExpandConstant('{app}\_internal\config.toml');
  Kept := ExpandConstant('{app}\config.toml.keep');
  if (CurStep = ssInstall) and FileExists(Custom) then
    FileCopy(Custom, Kept, False);
  if (CurStep = ssPostInstall) and FileExists(Kept) then
  begin
    FileCopy(Kept, Custom, False);
    DeleteFile(Kept);
  end;
end;

{ Cập nhật im lặng mà lỗi: không để app biến mất không lời giải thích.
  Chưa đụng tới file thì mở lại bản cũ; đã thay file dở dang thì báo người dùng cài lại. }
procedure DeinitializeSetup();
var
  ErrorCode: Integer;
begin
  if (not WizardSilent) or Installed then
    Exit;
  if FilesTouched then
  begin
    if MsgBox('The ChessCoach update did not finish. Your data is safe.' + #13#10#13#10 +
              'Open the download page to install it again?', mbError, MB_YESNO) = IDYES then
      ShellExec('open', '{#AppRepo}/releases/latest', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
  end
  else if FileExists(ExpandConstant('{localappdata}\Programs\{#AppName}\{#AppExe}')) then
    Exec(ExpandConstant('{localappdata}\Programs\{#AppName}\{#AppExe}'), '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
end;
