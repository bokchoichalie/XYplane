; Inno Setup 6 installer script for XYplane.
; Pass /DAppVersion=x.y.z from build.ps1 or compile directly from packaging/.

#ifndef AppVersion
  #define AppVersion "0.1.1"
#endif

[Setup]
AppId={{8C3E6B2D-7F19-4C4B-9D82-6E4F1B8A2D51}}
AppName=XYplane
AppVersion={#AppVersion}
AppVerName=XYplane {#AppVersion}
AppPublisher=bokchoichalie
AppPublisherURL=https://bokchoichalie.github.io/XYplane/
AppSupportURL=https://github.com/bokchoichalie/XYplane/issues
AppUpdatesURL=https://github.com/bokchoichalie/XYplane/releases
DefaultDirName={autopf}\XYplane
DisableDirPage=no
DefaultGroupName=XYplane
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
LicenseFile=..\LICENSE
SetupIconFile=..\branding\windows\xyplane-light.ico
UninstallDisplayIcon={app}\XYplane.exe
OutputDir=..\dist
OutputBaseFilename=XYplane-{#AppVersion}-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "associatexyp"; Description: "Associate .xyp project files with XYplane"; GroupDescription: "File associations:"

[Files]
Source: "..\dist\XYplane\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\XYplane"; Filename: "{app}\XYplane.exe"
Name: "{autodesktop}\XYplane"; Filename: "{app}\XYplane.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.xyp"; ValueType: string; ValueName: ""; ValueData: "XYplane.Project"; Flags: uninsdeletevalue; Tasks: associatexyp
Root: HKA; Subkey: "Software\Classes\XYplane.Project"; ValueType: string; ValueName: ""; ValueData: "XYplane Project"; Flags: uninsdeletekey; Tasks: associatexyp
Root: HKA; Subkey: "Software\Classes\XYplane.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\XYplane.exe,0"; Tasks: associatexyp
Root: HKA; Subkey: "Software\Classes\XYplane.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\XYplane.exe"" ""%1"""; Tasks: associatexyp

[Run]
Filename: "{app}\XYplane.exe"; Description: "{cm:LaunchProgram,XYplane}"; Flags: nowait postinstall skipifsilent
