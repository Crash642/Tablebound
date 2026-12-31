; Inno Setup script of the Windows installer (ADR-0010, docs/DEVELOPMENT.ru.md). Built by desktop/build.ps1.
; Per-user install without admin rights (no UAC prompt). The program goes to
; %LOCALAPPDATA%\Programs\Tablebound; campaigns and saves live separately in
; %LOCALAPPDATA%\Tablebound and are NOT removed on uninstall.

#ifndef AppVersion
  #define AppVersion "0.3.3"
#endif
; F21: build.ps1 passes the staging folder of THIS build (/DSourceDir=... /O...): nothing left over from an earlier build
#ifndef SourceDir
  #define SourceDir "dist\Tablebound"
#endif

[Setup]
AppId={code:Identity}
UsePreviousLanguage=no
UsePreviousPrivileges=no
CreateUninstallRegKey=not IsRehearsal
UpdateUninstallLogAppName=no
AppName=Tablebound
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}.0
VersionInfoProductVersion={#AppVersion}.0
VersionInfoTextVersion={#AppVersion}
VersionInfoProductTextVersion={#AppVersion}
AppPublisher=Crash642
AppPublisherURL=https://github.com/Crash642/Tablebound
DefaultDirName={localappdata}\Programs\Tablebound
DefaultGroupName=Tablebound
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=dist
OutputBaseFilename=Tablebound-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE
UninstallDisplayIcon={app}\Tablebound.exe
CloseApplications=yes

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
ru.LanGroup=Телефоны в локальной сети:
ru.LanFirewall=Разрешить телефонам подключаться к Tablebound по локальной сети (одно правило брандмауэра Windows только для этой программы и только из локальной сети; Windows спросит права администратора)
en.LanGroup=Phones on the local network:
en.LanFirewall=Let phones connect to Tablebound over the local network (one Windows Firewall rule for this app only, local network only; Windows asks for administrator rights)

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
; P0-LAN: a per-user install cannot add a firewall rule by itself, and without one a phone times out on a
; "Public" Wi-Fi. The same narrow rule the app offers in its LAN panel: inbound TCP, this exe, local subnet.
Name: "lanfirewall"; Flags: unchecked; Description: "{cm:LanFirewall}"; GroupDescription: "{cm:LanGroup}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Tablebound"; Filename: "{app}\Tablebound.exe"; Check: not IsRehearsal
Name: "{group}\{cm:UninstallProgram,Tablebound}"; Filename: "{uninstallexe}"; Check: not IsRehearsal
Name: "{userdesktop}\Tablebound"; Filename: "{app}\Tablebound.exe"; Tasks: desktopicon; Check: not IsRehearsal

Name: "{app}\Tablebound Test"; Filename: "{app}\Tablebound.exe"; Check: IsRehearsal

[Run]
Filename: "{cmd}"; Parameters: "/c netsh advfirewall firewall delete rule name=all dir=in program=""{app}\Tablebound.exe"" & netsh advfirewall firewall add rule name=""Tablebound LAN (phones, local subnet)"" dir=in action=allow program=""{app}\Tablebound.exe"" protocol=TCP remoteip=localsubnet profile=any enable=yes"; Verb: runas; Flags: shellexec runhidden waituntilterminated; Tasks: lanfirewall; Check: not IsRehearsal
Filename: "{app}\Tablebound.exe"; Description: "{cm:LaunchProgram,Tablebound}"; Flags: nowait postinstall skipifsilent; Check: not IsRehearsal

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Tablebound LAN (phones, local subnet)"""; Verb: runas; Flags: shellexec runhidden waituntilterminated; Tasks: lanfirewall; RunOnceId: "TbLanFirewall"

[Code]
// A local packaging rehearsal uses its own id, directory and shortcut, without shell integration.
function IsRehearsal: Boolean;
begin
  Result := ExpandConstant('{param:TBREHEARSAL|0}') = '1';
end;

function Identity(Param: String): String;
begin
  if IsRehearsal then Result := '{A4C6E36C-8A33-4396-A1C3-CD126B46495F}'
  else Result := '{6B1F4E2A-8C3D-4F5B-9A7E-2D8C1B0E5F34}';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  if IsRehearsal and (not WizardSilent or IsTaskSelected('lanfirewall') or
     (not FileExists(ExpandConstant('{app}\.tablebound-rehearsal')))) then
    Result := 'The rehearsal requires a separate empty test directory and disabled firewall tasks.';
end;
