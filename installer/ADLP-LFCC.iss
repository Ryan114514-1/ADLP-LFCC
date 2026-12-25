#define MyAppName "ADLP-LFCC"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "ADLP-LFCC contributors"
#define MyAppExeName "ADLP-LFCC.exe"

[Setup]
AppId={{C870958B-06C7-4A0C-BFD5-096350A6BD0B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\ADLP-LFCC
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist\installer
OutputBaseFilename=ADLP-LFCC-Setup-2.0.0
SetupIconFile=..\assets\adlp_lfcc.ico
UninstallDisplayIcon={app}\assets\adlp_lfcc.ico
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE
InfoBeforeFile=BEFORE-INSTALL.txt
AllowNoIcons=yes
CloseApplications=yes
RestartApplications=no
VersionInfoVersion=2.0.0.0
VersionInfoDescription=ADLP-LFCC Setup
VersionInfoCompany={#MyAppPublisher}

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："; Flags: checkedonce

[Files]
Source: "..\..\dist\ADLP-LFCC-v2.0.0\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\ADLP-LFCC"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\adlp_lfcc.ico"; Comment: "ADLP-LFCC — Windows 桌面搭档"
Name: "{autodesktop}\ADLP-LFCC"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\adlp_lfcc.ico"; Tasks: desktopicon; Comment: "ADLP-LFCC — Windows 桌面搭档"
Name: "{autoprograms}\卸载 ADLP-LFCC"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 ADLP-LFCC"; Flags: nowait postinstall skipifsilent
