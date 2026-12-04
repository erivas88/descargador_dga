; Instalador del Descargador SNIA (Inno Setup 6). Se compila con installer\build_installer.bat
#define MyAppName "Descargador SNIA - GP Consultores"
#define MyAppShort "Descargador-SNIA"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "GP Consultores"
#define MyAppExe "Descargador-SNIA.exe"

[Setup]
AppId={{B7C41E92-5D3A-4F68-9A0B-2E8C61D7F345}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppShort}
DefaultGroupName={#MyAppShort}
DisableProgramGroupPage=yes
; Instala solo para el usuario actual (sin pedir administrador); el usuario puede elegir "para todos".
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=Instalador_Descargador_SNIA_{#MyAppVersion}
SetupIconFile=..\assets\marca_gp.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
; Datos de versión del instalador (los programas sin ellos levantan más sospechas en los antivirus)
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Instalador de {#MyAppName}
VersionInfoProductName={#MyAppName}
VersionInfoCopyright=Copyright (c) {#MyAppPublisher}

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el &Escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "..\dist\Descargador-SNIA\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Abrir {#MyAppName}"; Flags: nowait postinstall skipifsilent

; Al desinstalar NO se borran los datos del usuario: el catálogo (%APPDATA%\DescargadorSNIA) ni los archivos
; descargados (Documentos\DescargadorSNIA).
