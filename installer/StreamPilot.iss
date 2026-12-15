; StreamPilot installer (Inno Setup 6). Built by tools\package.ps1, which passes /DAppVersion=x.y.z.
; Installs for the current user only: no administrator prompt, into %LOCALAPPDATA%\Programs\StreamPilot
; (a folder only that user can change). Your playlists and settings stay in %APPDATA%\StreamPilot and
; are kept on uninstall and update.

#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z (tools\package.ps1 does)
#endif

[Setup]
AppId={{B3E366CB-9CCA-4879-BB69-4075A4958E14}
AppName=StreamPilot
AppVersion={#AppVersion}
AppVerName=StreamPilot {#AppVersion}
AppPublisher=alanazi8
VersionInfoDescription=StreamPilot {#AppVersion} setup
VersionInfoProductName=StreamPilot
VersionInfoCopyright=Free software under the GNU GPL v3 or later
AppPublisherURL=https://github.com/alanazi8/TV-Pilot
AppSupportURL=https://github.com/alanazi8/TV-Pilot/issues
DefaultDirName={localappdata}\Programs\StreamPilot
DisableDirPage=auto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\release
OutputBaseFilename=StreamPilot-{#AppVersion}-setup
SetupIconFile=..\assets\streampilot.ico
UninstallDisplayIcon={app}\StreamPilot.exe
UninstallDisplayName=StreamPilot
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; An update replaces the app's files completely, so no old library lingers next to new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\StreamPilot\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\StreamPilot"; Filename: "{app}\StreamPilot.exe"
Name: "{autodesktop}\StreamPilot"; Filename: "{app}\StreamPilot.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\StreamPilot.exe"; Description: "Start StreamPilot"; Flags: nowait postinstall skipifsilent
