; Warshat AlMarkaz installer (Inno Setup 6)
; Data lives in %APPDATA%\WarshatAlMarkaz and is never touched by install/update/uninstall.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{7E4B1C2A-9F3D-4A6B-B8E1-2C5D6F7A8B90}
AppName=Warshat AlMarkaz
AppVersion={#AppVersion}
AppPublisher=Azhar Al Rabie Mall
DefaultDirName={localappdata}\Programs\WarshatAlMarkaz
DefaultGroupName=Warshat AlMarkaz
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=WarshatAlMarkaz-Setup-{#AppVersion}
SetupIconFile=icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\WarshatAlMarkaz\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Warshat AlMarkaz"; Filename: "{app}\WarshatAlMarkaz.exe"
Name: "{autodesktop}\Warshat AlMarkaz"; Filename: "{app}\WarshatAlMarkaz.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\WarshatAlMarkaz.exe"; Description: "Run Warshat AlMarkaz"; Flags: nowait postinstall skipifsilent
