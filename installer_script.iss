; Based on TDitbam-Streamer-Suite/installer_script.iss.
; Compiled by build_release.ps1, which passes the version from codex_offline/__init__.py.
#ifndef MyAppVersion
  #error Run build_release.ps1 instead of compiling this file directly.
#endif
#define MyAppName "Codex AI Offline"
#define MyAppPublisher "Tditbam"
#define MyAppURL "https://github.com/TDitbam/Codex-AI-offline"
#define MyAppExeName "CodexAIOffline.exe"

[Setup]
AppId={{6E0B0C0B-5C1F-4B57-9B7E-3C8C1B6D2F41}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} Setup
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
SetupIconFile=codex_offline\ui\icon.ico
OutputDir=installer
OutputBaseFilename=Codex-AI-Offline-Setup-v{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
; Program Files: the app can run elevated, so other programs must not be able to replace its files.
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=
; StopApp below closes the app.
CloseApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

[Languages]
Name: "thai"; MessagesFile: "compiler:Languages\Thai.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\CodexAIOffline\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; No old library files next to the new ones. Chats and settings are in %APPDATA% and stay.
Type: filesandordirs; Name: "{app}\parts"

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
{ Close the app before its files are replaced or removed: first politely, then by force. }
procedure StopApp;
var
  ResultCode, Waited: Integer;
  TaskKill: String;
begin
  TaskKill := ExpandConstant('{sys}\taskkill.exe');
  { 128: no such process. }
  Exec(TaskKill, '/IM {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Waited := 0;
  while (ResultCode <> 128) and (Waited < 5000) do
  begin
    Sleep(500);
    Waited := Waited + 500;
    Exec(TaskKill, '/IM {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  end;
  if ResultCode <> 128 then
    Exec(TaskKill, '/F /T /IM {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  { Give Windows a moment to release the file handles. }
  Sleep(500);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopApp;
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  StopApp;
  Result := True;
end;
