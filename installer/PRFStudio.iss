; Martek PRF Studio v1.5.1 - Inno Setup script
; Build with:  ISCC /DMyAppVersion=1.5.1 installer\PRFStudio.iss   (build_installer.bat does this for you)
#ifndef MyAppVersion
  #define MyAppVersion "1.5.1"
#endif
#define MyAppName "Martek PRF Studio"
#define MyAppPublisher "Martek"
#define MyAppExe "Martek PRF Studio.exe"

[Setup]
; Never change this GUID: it is how Windows recognizes an upgrade of the same app.
AppId={{6D1B6C0E-4C5A-4F0B-9B7E-2A3E5B1F9C47}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion={#MyAppVersion}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Per-user install by default (no administrator needed); the dialog lets the user choose all users.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist-installer
OutputBaseFilename=Martek_PRF_Studio_Setup_v{#MyAppVersion}
SetupIconFile=prfstudio.ico
WizardImageFile=wizard_large.bmp
WizardSmallImageFile=wizard_small.bmp
UninstallDisplayIcon={app}\{#MyAppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked
Name: "prfassoc"; Description: "Open &.prf files with {#MyAppName} (double-click a profile to edit it)"; GroupDescription: "File association:"; Flags: unchecked

[Files]
Source: "..\dist\{#MyAppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\prfstudio\assets\User_Guide.pdf"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autoprograms}\{#MyAppName} User Guide"; Filename: "{app}\User_Guide.pdf"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.prf\OpenWithProgids"; ValueType: string; ValueName: "Martek.PRFStudio.prf"; ValueData: ""; Flags: uninsdeletevalue; Tasks: prfassoc
Root: HKA; Subkey: "Software\Classes\Martek.PRFStudio.prf"; ValueType: string; ValueData: "NetLogger club profile"; Flags: uninsdeletekey; Tasks: prfassoc
Root: HKA; Subkey: "Software\Classes\Martek.PRFStudio.prf\DefaultIcon"; ValueType: string; ValueData: "{app}\{#MyAppExe},0"; Tasks: prfassoc
Root: HKA; Subkey: "Software\Classes\Martek.PRFStudio.prf\shell\open\command"; ValueType: string; ValueData: """{app}\{#MyAppExe}"" ""%1"""; Tasks: prfassoc

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Start {#MyAppName}"; Flags: nowait postinstall skipifsilent
