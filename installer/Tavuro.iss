#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z (tools\package.ps1 does)
#endif

[Setup]
AppId={{B3E366CB-9CCA-4879-BB69-4075A4958E14}
AppName=Tavuro
AppVersion={#AppVersion}
AppVerName=Tavuro {#AppVersion}
AppPublisher=alanazi8
VersionInfoDescription=Tavuro {#AppVersion} setup
VersionInfoProductName=Tavuro
VersionInfoCopyright=Free software under the GNU GPL v3 or later
AppPublisherURL=https://github.com/alanazi8/Tavuro
AppSupportURL=https://github.com/alanazi8/Tavuro/issues
DefaultDirName={localappdata}\Programs\Tavuro
DisableDirPage=auto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\release
OutputBaseFilename=Tavuro-{#AppVersion}-setup
SetupIconFile=..\assets\tavuro.ico
UninstallDisplayIcon={app}\Tavuro.exe
UninstallDisplayName=Tavuro
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; An update replaces the app's files completely, so no old library lingers next to new ones.
Type: filesandordirs; Name: "{app}\_internal"
; The app's name until 2.0.1.
Type: files; Name: "{app}\StreamPilot.exe"
Type: files; Name: "{autoprograms}\StreamPilot.lnk"
Type: files; Name: "{autodesktop}\StreamPilot.lnk"

[Files]
Source: "..\dist\Tavuro\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Tavuro"; Filename: "{app}\Tavuro.exe"
Name: "{autodesktop}\Tavuro"; Filename: "{app}\Tavuro.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Tavuro.exe"; Description: "Start Tavuro"; Flags: nowait postinstall skipifsilent
; An update started from the app is silent, and opens the app again.
Filename: "{app}\Tavuro.exe"; Flags: nowait; Check: Updating

[Code]
function Updating: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

{ The app closes right after it starts its own update. Files are replaced only once it's gone: no half updates. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  I: Integer;
  Exe: TFileStream;
  Free: Boolean;
begin
  Result := '';
  if not Updating then
    Exit;
  Free := False;
  for I := 1 to 160 do
  begin
    try
      Exe := TFileStream.Create(ExpandConstant('{app}\Tavuro.exe'), fmOpenReadWrite);
      Exe.Free;
      Free := True;
    except
      Sleep(250);
    end;
    if Free then
      Exit;
  end;
  Result := 'Tavuro is still running. Nothing was changed.';
end;
