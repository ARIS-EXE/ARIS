
#define MyAppName "ARIS"
#define MyAppVersion "1.3.0"
#define MyAppPublisher "ARIS"
#define MyAppExeName "ARIS.exe"

[Setup]
AppId={{8F5E4D2A-7C31-4A96-B6D8-91F4E8A23710}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
LicenseFile=LICENSE.txt
DefaultDirName={autopf}\RC Inventory
DefaultGroupName=ARIS
OutputDir=installer
OutputBaseFilename=ARIS_Setup_{#MyAppVersion}

Compression=lzma
SolidCompression=yes

ArchitecturesInstallIn64BitMode=x64os
PrivilegesRequired=admin

UninstallDisplayIcon={app}\{#MyAppExeName}
AppVerName={#MyAppName} {#MyAppVersion}
UninstallDisplayName={#MyAppName}
VersionInfoDescription={#MyAppName}
VersionInfoProductName={#MyAppName}
VersionInfoCompany={#MyAppPublisher}
VersionInfoVersion={#MyAppVersion}

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; GroupDescription: "Дополнительные ярлыки:"; Flags: unchecked
[InstallDelete]
Type: files; Name: "{app}\_internal\PySide6\Qt6Charts.dll"
Type: files; Name: "{app}\_internal\PySide6\QtCharts.pyd"
Type: files; Name: "{app}\_internal\PySide6\Qt6VirtualKeyboard.dll"
Type: files; Name: "{app}\_internal\PySide6\plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll"
[Files]
Source: "dist\RC_Inventory\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_SOURCE_ACCESS.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\ARIS"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\ARIS"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить ARIS"; Flags: nowait postinstall skipifsilent
