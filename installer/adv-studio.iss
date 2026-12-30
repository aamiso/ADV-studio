; Instalador de ADV Studio (Inno Setup). Se arma en el flujo "Publicar release" con: iscc installer\adv-studio.iss
; Instala por usuario (no pide administrador): así el launcher puede actualizarse solo sin permisos especiales.
#define Ver GetEnv("ADV_VERSION")
#if Ver == ""
  #define Ver "0.0.0"
#endif

[Setup]
AppId={{036BE81B-852F-4033-B44D-B1D5002C7A56}
AppName=ADV Studio
AppVersion={#Ver}
AppPublisher=ADV Studio
DefaultDirName={localappdata}\Programs\ADV Studio
DefaultGroupName=ADV Studio
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\assets\logo.ico
UninstallDisplayIcon={app}\ADV-Launcher.exe
OutputDir=..\dist
OutputBaseFilename=ADV-Studio-Setup
Compression=lzma2
SolidCompression=yes
DisableProgramGroupPage=yes
CloseApplications=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "..\dist\ADV-Launcher\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\ADV Studio"; Filename: "{app}\ADV-Launcher.exe"
Name: "{autodesktop}\ADV Studio"; Filename: "{app}\ADV-Launcher.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ADV-Launcher.exe"; Description: "Abrir ADV Studio"; Flags: nowait postinstall skipifsilent
; Actualización desde el launcher (instalación silenciosa): se vuelve a abrir solo.
Filename: "{app}\ADV-Launcher.exe"; Flags: nowait; Check: WizardSilent
