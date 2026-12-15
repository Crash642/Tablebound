; Inno Setup script — G0.P packaging spike (docs/PACKAGING_SPIKE.md). Built by desktop/build.ps1.
; Per-user install without admin rights (no UAC prompt). The program goes to
; %LOCALAPPDATA%\Programs\Tablebound; campaigns and saves live separately in
; %LOCALAPPDATA%\Tablebound and are NOT removed on uninstall.

#ifndef AppVersion
  #define AppVersion "0.1.0-spike"
#endif

[Setup]
AppId={{6B1F4E2A-8C3D-4F5B-9A7E-2D8C1B0E5F34}
AppName=Tablebound
AppVersion={#AppVersion}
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

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\Tablebound\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Tablebound"; Filename: "{app}\Tablebound.exe"
Name: "{group}\{cm:UninstallProgram,Tablebound}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Tablebound"; Filename: "{app}\Tablebound.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Tablebound.exe"; Description: "{cm:LaunchProgram,Tablebound}"; Flags: nowait postinstall skipifsilent
