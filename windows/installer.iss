; Inno Setup script for Xclude.  Build after PyInstaller:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" windows\installer.iss
; Output: windows\Output\Xclude-Setup-<version>.exe
; Installs for the current user only, so no administrator rights are needed.

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppName "Xclude"
#define MyAppExe "Xclude.exe"
#define MyMutex "Xclude.SingleInstance"

[Setup]
AppId={{6F1C2A7E-4B9D-4E0A-9C61-2D7B5E3A8F10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Xclude
DefaultDirName={autopf}\{#MyAppName}
; Same AppId as the earlier Shieldly builds, so this upgrades that install in place
; (one entry in Apps). Always use the new folder name, not the old Shieldly folder.
UsePreviousAppDir=no
UsePreviousGroup=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=Xclude-Setup-{#MyAppVersion}
SetupIconFile=brand\out\xclude.ico
; Brand images (made by make_brand_assets.py), several sizes for high-DPI screens.
WizardImageFile=brand\out\wizard-100.bmp,brand\out\wizard-125.bmp,brand\out\wizard-150.bmp,brand\out\wizard-200.bmp,brand\out\wizard-250.bmp
WizardSmallImageFile=brand\out\wizard-small-100.bmp,brand\out\wizard-small-125.bmp,brand\out\wizard-small-150.bmp,brand\out\wizard-small-200.bmp,brand\out\wizard-small-250.bmp
UninstallDisplayIcon={app}\{#MyAppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; No AppMutex: the uninstaller handles a running Xclude itself (see InitializeUninstall),
; and Setup stops a running copy before updating it (PrepareToInstall).
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "startup"; Description: "Start {#MyAppName} when I sign in to Windows"; GroupDescription: "Start-up:"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Leftovers from the app's earlier name, Shieldly: program folder, shortcuts and logs.
; (Settings in %APPDATA%\Shieldly are moved over by Xclude itself on first start.)
Type: filesandordirs; Name: "{autopf}\Shieldly"
Type: files; Name: "{autoprograms}\Shieldly.lnk"
Type: files; Name: "{autoprograms}\Uninstall Shieldly.lnk"
Type: files; Name: "{autodesktop}\Shieldly.lnk"
Type: filesandordirs; Name: "{localappdata}\Shieldly"

[Files]
Source: "..\dist\Xclude\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autoprograms}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
; Remove the earlier name's start-with-Windows entry (Xclude's own is added below).
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Shieldly"; Flags: deletevalue
; Same value the app's own "Start with Windows" switch reads and writes.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyAppName}"; ValueData: """{app}\{#MyAppExe}"" --background"; Tasks: startup; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Start {#MyAppName} now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM {#MyAppExe} /F"; Flags: runhidden; RunOnceId: "StopApp"

[UninstallDelete]
; Log and saved captures. Settings in %APPDATA%\Xclude are kept for a reinstall.
Type: filesandordirs; Name: "{localappdata}\{#MyAppName}"

[Code]
// Stop a running copy (and one under the earlier name) so its files can be replaced.
// The app starts again at the end of Setup.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM Shieldly.exe /F', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM {#MyAppExe} /F', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;

// The start-with-Windows value may also have been set from the app's own menu.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', '{#MyAppName}');
    RegDeleteKeyIncludingSubkeys(HKEY_CURRENT_USER, 'Software\Xclude');
  end;
end;

// Removing Xclude follows the same wait as pausing or quitting, so an urge can't
// switch it off in a moment. It never traps anyone:
//  * if Xclude isn't running, there is nothing to protect and removal goes ahead;
//  * a silent uninstall (used by IT tools) is not blocked;
//  * otherwise the user can start the wait here, and remove it once it's over.
// The app writes UninstallReadyUntil (local time, yyyymmddhhnnss) when the wait is done.
function InitializeUninstall(): Boolean;
var
  ReadyUntil: String;
  WaitHours: Cardinal;
begin
  Result := True;
  if UninstallSilent then exit;
  if not CheckForMutexes('{#MyMutex}') then exit;
  if RegQueryStringValue(HKEY_CURRENT_USER, 'Software\Xclude', 'UninstallReadyUntil', ReadyUntil) then
    if CompareStr(GetDateTimeString('yyyymmddhhnnss', #0, #0), ReadyUntil) <= 0 then exit;
  if not RegQueryDWordValue(HKEY_CURRENT_USER, 'Software\Xclude', 'WaitHours', WaitHours) then
    WaitHours := 2;
  if MsgBox('You set Xclude to wait ' + IntToStr(WaitHours) + ' hours before it can be removed. ' +
            'The wait gives an urge time to pass.' + #13#10#13#10 +
            'Start the wait now? Xclude will tell you when removal is ready. Then right-click ' +
            'the X in the tray and choose Remove Xclude > Remove Xclude now.',
            mbConfirmation, MB_YESNO) = IDYES then
    RegWriteDWordValue(HKEY_CURRENT_USER, 'Software\Xclude', 'UninstallRequested', 1);
  Result := False;
end;
