; AJi Wispr - Inno Setup installer script

#define MyAppName "AJi Wispr"
#define MyAppVersion "0.2.0"
#define MyAppPublisher "AJi"
#define MyAppExeName "AJi_Wispr.exe"

[Setup]
AppId={{8A9F2F70-1D7E-4A2D-8B5E-AJI-WISPR-0001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppVerName={#MyAppName} {#MyAppVersion}
DefaultDirName={autopf}\AJi Wispr
DefaultGroupName=AJi Wispr
DisableProgramGroupPage=yes
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
OutputDir=installer_output
OutputBaseFilename=AJi_Wispr_Setup_{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#MyAppName} {#MyAppVersion}
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "在桌面创建快捷方式"; GroupDescription: "其他选项:"; Flags: unchecked
Name: "startupicon"; Description: "Windows 开机时自动启动"; GroupDescription: "其他选项:"; Flags: unchecked

[Files]
; Bundle everything from PyInstaller dist except .env (which goes per-user)
Source: "dist\AJi_Wispr\*"; DestDir: "{app}"; Excludes: ".env"; Flags: ignoreversion recursesubdirs createallsubdirs
; Per-user .env (only created if missing - upgrades won't overwrite user's settings)
Source: "dist\AJi_Wispr\.env"; DestDir: "{userappdata}\AJi_Wispr"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyAppName}"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: startupicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Remove cached __pycache__ etc that the app may create
Type: filesandordirs; Name: "{app}\_internal\__pycache__"