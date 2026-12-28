; Per-user installer: no administrator rights, settings and recordings stay in
; %LOCALAPPDATA%\BabeaVoice and survive both updates and removal.
; Built by build-windows.ps1 when Inno Setup 6 is installed.
#define Root "..\build-studio"

[Setup]
AppId={{6E0D8B0A-5C1B-4B55-9C0C-7B6A1F2D9E31}
AppName=BabeaT Studio
AppVersion={#AppVersion}
AppPublisher=BabeaT
DefaultDirName={localappdata}\Programs\BabeaT Studio
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
LicenseFile=..\LICENSE
SetupIconFile=ui\brand\studio.ico
UninstallDisplayIcon={app}\BabeaTStudio.exe
OutputDir={#Root}
OutputBaseFilename=BabeaTStudio-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
; An update must not bring back what the user removed or switched off.
UsePreviousTasks=no

[Tasks]
Name: desktopicon; Description: "在桌面放一个图标"; Flags: checkedonce
Name: autostart; Description: "开机自动放进托盘（走蓝牙开会要用）"; Flags: checkedonce

[Files]
Source: "{#Root}\dist\BabeaTStudio\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{userprograms}\BabeaT Studio"; Filename: "{app}\BabeaTStudio.exe"
Name: "{userdesktop}\BabeaT Studio"; Filename: "{app}\BabeaTStudio.exe"; Tasks: desktopicon

[Run]
; The program itself offers the speech models and the virtual sound card.
Filename: "{app}\BabeaTStudio.exe"; Description: "打开 BabeaT Studio"; Flags: postinstall nowait skipifsilent

[Registry]
; The program reads and changes the same value (deps_win.set_autostart).
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "BabeaT Studio"; ValueType: string; \
  ValueData: """{app}\BabeaTStudio.exe"" --tray"; Tasks: autostart
; Removed with the program, whoever wrote it.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "BabeaT Studio"; ValueType: none; Flags: uninsdeletevalue
