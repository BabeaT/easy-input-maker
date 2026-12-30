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

[Code]
{ Studio lives in the tray, so it usually runs during an update. Ask it to
  finish, then end what is left: files in use would stop the update. }
procedure EndStudio(Knows: Boolean);
var
  Code: Integer;
begin
  if Knows and FileExists(ExpandConstant('{app}\BabeaTStudio.exe')) then
    Exec(ExpandConstant('{app}\BabeaTStudio.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im BabeaTStudio.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(500);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Text: String;
  Installed, First: Int64;
begin
  { Versions before 3.4.0 do not know --quit and would open their window. }
  EndStudio(RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E0D8B0A-5C1B-4B55-9C0C-7B6A1F2D9E31}_is1', 'DisplayVersion', Text)
    and StrToVersion(Text, Installed) and StrToVersion('3.4.0', First) and (ComparePackedVersion(Installed, First) >= 0));
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
    EndStudio(True);
end;
