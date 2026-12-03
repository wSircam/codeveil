; Inno Setup script for codeveil (per-user install, no admin rights needed).
; Build with:  iscc /DAppVersion=0.1.0 packaging\windows\codeveil.iss
; Expects the PyInstaller one-folder output at dist\codeveil\ (relative to the repo root).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
; CODE SIGNING (placeholder): define a SignTool in Inno Setup and add
;   SignTool=codeveilsign
; once a Windows certificate exists.
AppId={{6E0B7C5A-3F3D-4C54-9B5B-5C0DEFE11A01}
AppName=codeveil
AppVersion={#AppVersion}
AppPublisher=codeveil
DefaultDirName={localappdata}\Programs\codeveil
DefaultGroupName=codeveil
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
OutputDir=..\..\dist\release
OutputBaseFilename=codeveil-{#AppVersion}-windows-x64-setup
UninstallDisplayName=codeveil
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked

[Files]
Source: "..\..\dist\codeveil\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\codeveil"; Filename: "{app}\codeveil.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\codeveil"; Filename: "{app}\codeveil.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\codeveil.exe"; Description: "Start codeveil"; Flags: postinstall nowait skipifsilent unchecked
