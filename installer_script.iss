; Based on TDitbam-Streamer-Suite/installer_script.iss.
; Compiled by build_release.ps1, which passes the version from codex_offline/__init__.py.
#ifndef MyAppVersion
  #error Run build_release.ps1 instead of compiling this file directly.
#endif
#define MyAppName "Codex AI Offline"
#define MyAppPublisher "Tditbam"
#define MyAppURL "https://github.com/TDitbam/Codex-AI-offline"
#define MyAppExeName "CodexAIOffline.exe"
; The same as APP_ID in codex_offline/ui/app.py: one button with our icon in the taskbar.
#define MyAppId "TDitbam.CodexAIOffline"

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

; Optional programs; tools\fetch_third_party.py gets them (fixed versions, SHA-256).
#ifexist "third_party\image\sd-cli.exe"
  #define WithImage
#endif
; VB-CABLE must not be part of another installer without the agreement of its author (its readme.txt),
; so it is only added by build_release.ps1 -WithCable. Never publish such an installer without that agreement.
#ifdef AddCable
  #define WithCable
#endif

[Languages]
Name: "thai"; MessagesFile: "compiler:Languages\Thai.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

#ifdef WithImage
Name: "image"; Description: "{cm:AddImage}"; GroupDescription: "{cm:Extras}"
#endif
#ifdef WithCable
; Shown only when VB-CABLE is not installed yet. Never uninstalled with the app.
Name: "vbcable"; Description: "{cm:AddCable}"; GroupDescription: "{cm:Extras}"; Flags: unchecked; Check: not VbCableInstalled
#endif

[CustomMessages]
thai.Extras=โปรแกรมเสริม:
english.Extras=Extra programs:
thai.AddImage=ตัวสร้างรูป stable-diffusion.cpp (โมเดล 6.5 GB ดาวน์โหลดภายหลังในโปรแกรม)
english.AddImage=Picture maker stable-diffusion.cpp (its 6.5 GB model is downloaded later in the app)
thai.AddCable=VB-CABLE ของ VB-Audio สำหรับส่งเสียงเข้าไมค์ (donationware, www.vb-cable.com) ต้องรีสตาร์ตเครื่อง
english.AddCable=VB-CABLE by VB-Audio, sends the spoken notices to a microphone (donationware, www.vb-cable.com), needs a restart
thai.CableRun=กำลังติดตั้ง VB-CABLE...
english.CableRun=Installing VB-CABLE...
thai.CableBad=ไม่ได้ติดตั้ง VB-CABLE เพราะตรวจลายเซ็นดิจิทัลไม่ผ่าน ดาวน์โหลดได้ที่ https://vb-audio.com/Cable/
english.CableBad=VB-CABLE was not installed: its digital signature is not valid. Get it from https://vb-audio.com/Cable/

[Files]
Source: "dist\CodexAIOffline\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
#ifdef WithImage
Source: "third_party\image\*"; Excludes: "sd-server.exe,start-server.*"; DestDir: "{app}\third_party\image"; Flags: ignoreversion; Tasks: image
#endif
#ifdef WithCable
Source: "third_party\vbcable\*"; DestDir: "{app}\third_party\vbcable"; Flags: ignoreversion; Tasks: vbcable
#endif

[InstallDelete]
; No old library files next to the new ones. Chats and settings are in %APPDATA% and stay.
Type: filesandordirs; Name: "{app}\parts"

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "{#MyAppId}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "{#MyAppId}"; Tasks: desktopicon

[Run]
#ifdef WithCable
Filename: "{app}\third_party\vbcable\VBCABLE_Setup_x64.exe"; Parameters: "-i -h"; WorkingDir: "{app}\third_party\vbcable"; StatusMsg: "{cm:CableRun}"; Tasks: vbcable; Flags: waituntilterminated; Check: VbCableSignatureOk; AfterInstall: VbCableAfterInstall
#endif
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
var
  VbCableRan: Boolean;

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

function VbCableInstalled: Boolean;
begin
  Result := RegKeyExists(HKLM64, 'SYSTEM\CurrentControlSet\Services\VBAudioVACMME');
end;

{ Run the VB-Audio setup only when Windows reports a valid signature from VB-Audio. }
function VbCableSignatureOk: Boolean;
var
  ResultCode: Integer;
  Setup, OutFile, Command: String;
  Output: AnsiString;
begin
  Result := False;
  Setup := ExpandConstant('{app}\third_party\vbcable\VBCABLE_Setup_x64.exe');
  OutFile := ExpandConstant('{tmp}\vbcable-signature.txt');
  Command := '-NoProfile -NonInteractive -Command "$s = Get-AuthenticodeSignature -LiteralPath ''' + Setup +
    '''; Set-Content -LiteralPath ''' + OutFile + ''' -Value ($s.Status.ToString() + ''|'' + $s.SignerCertificate.Subject)"';
  if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Command, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and
     LoadStringFromFile(OutFile, Output) then
    Result := (Pos('Valid|', String(Output)) = 1) and (Pos('BUREL VINCENT', Uppercase(String(Output))) > 0);
  if not Result then
    SuppressibleMsgBox(CustomMessage('CableBad'), mbError, MB_OK, IDOK);
end;

procedure VbCableAfterInstall;
begin
  VbCableRan := True;
end;

{ VB-Audio requires a restart to finish installing the driver; Setup asks the user. }
function NeedRestart: Boolean;
begin
  Result := VbCableRan and VbCableInstalled;
end;

function InitializeUninstall(): Boolean;
begin
  StopApp;
  Result := True;
end;
