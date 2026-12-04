; HSYNC Desktop — Windows installer (Inno Setup 6)
;
; Per-user install (no admin). The frozen GUI is self-contained (it embeds the
; hsync client engine), so nothing else is required.
;
; Built by .github/workflows/release.yml (windows-amd64 matrix entry), which
; compiles the .exe first and passes:
;   /DAppVersion=<semver>     /DSourceExe=<path to hsync-desktop.exe>
;   /DOutDir=<output dir>     /DIconPath=<path to icon.ico>   (optional)

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
; Numeric file version (up to four dot-separated numbers). The workflow passes
; the SemVer stripped of its prerelease/build suffix.
#ifndef VersionInfoVersion
  #define VersionInfoVersion "0.0.0.0"
#endif
#ifndef SourceExe
  #define SourceExe "hsync-desktop.exe"
#endif
#ifndef OutDir
  #define OutDir "."
#endif
; Frozen executable name; the [Code] kill path must match it exactly and the
; guard in tests/test_windows_installer.py ties it to compile.sh's APP_NAME.
#define AppExeName "hsync-desktop.exe"

[Setup]
AppId={{7B2D4C55-9E3A-4C7B-8A12-3D4E5F607182}
AppName=HSYNC Desktop
AppVersion={#AppVersion}
AppVerName=HSYNC Desktop {#AppVersion}
VersionInfoVersion={#VersionInfoVersion}
AppPublisher=HSYNC
AppPublisherURL=https://github.com/albertsdk/hsync-desktop
DefaultDirName={localappdata}\Programs\HSYNC Desktop
DefaultGroupName=HSYNC
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename=hsync-desktop-{#AppVersion}-windows-amd64-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Qt 6.12 (PySide6) supports Windows 10 1809+ (build 17763) and Windows 11 only,
; and the frozen bundle is x64: refuse older systems and Arm64.
MinVersion=10.0.17763
ArchitecturesAllowed=x64compatible and not arm64
ArchitecturesInstallIn64BitMode=x64compatible
#ifdef IconPath
SetupIconFile={#IconPath}
#endif
UninstallDisplayName=HSYNC Desktop
UninstallDisplayIcon={app}\{#AppExeName}
; The GUI hides to the tray instead of quitting on a close request
; (hsync_desktop/main_window/lifecycle.py::LifecycleMixin.closeEvent), so the
; Restart Manager would never release {app}\{#AppExeName} and Setup would loop on
; its "file in use" prompt. The running instance is terminated in [Code] instead.
CloseApplications=no
RestartApplications=no

[Files]
Source: "{#SourceExe}"; DestDir: "{app}"; Flags: ignoreversion

[Registry]
; The app writes this autostart value at runtime (autostart.py::_WINDOWS_RUN_VALUE);
; remove it on uninstall so login does not point at a deleted executable.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: none; ValueName: "HSYNC Desktop"; \
    Flags: uninsdeletevalue dontcreatekey

[Icons]
Name: "{group}\HSYNC"; Filename: "{app}\{#AppExeName}"; \
    IconFilename: "{app}\{#AppExeName}"
Name: "{group}\Uninstall HSYNC"; Filename: "{uninstallexe}"
Name: "{userdesktop}\HSYNC"; Filename: "{app}\{#AppExeName}"; \
    IconFilename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; \
    GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Run]
Filename: "{app}\{#AppExeName}"; \
    Description: "Launch HSYNC Desktop"; Flags: postinstall nowait skipifsilent

[Code]
{ Terminate every running instance so the file copy can replace the executable.
  A close request cannot do it: the window hides to the tray and keeps running,
  which is exactly what made the Restart Manager prompt loop. taskkill answers
  with 0 when it killed something and 128 when no such process exists; the
  PyInstaller onefile bootloader and the app it spawns share the image name and
  exit asynchronously, hence the retry loop. }
procedure KillRunningApp();
var
  Attempt: Integer;
  ResultCode: Integer;
begin
  for Attempt := 1 to 10 do
  begin
    if not Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM {#AppExeName}',
      '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    begin
      Log('taskkill could not be started: ' + SysErrorMessage(ResultCode));
      Exit;
    end;
    if ResultCode <> 0 then
      Exit;
    Sleep(200);
  end;
  Log('a {#AppExeName} process survived 10 termination attempts');
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    KillRunningApp();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    KillRunningApp();
end;
