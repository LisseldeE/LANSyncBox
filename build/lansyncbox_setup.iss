#define MyAppName "LANSyncBox"
#ifndef MyAppVersion
  #define MyAppVersion "1.2.2.0"
#endif
#define MyAppPublisher "Lisselde_E"
#define MyAppExeName "LANSyncBox.exe"
#define MyAppSrcDir "dist\LANSyncBox.dist"
#define MyAppVersionStr MyAppName + " " + MyAppVersion
#define MyAppId "{{EE2BE98A-9E6F-4B94-A0EC-5646B8700116}"
#define MyAppIdKey "{EE2BE98A-9E6F-4B94-A0EC-5646B8700116}_is1"
#define MyStandardAppIdKey "{AFCA0D26-F6B7-442C-9A77-C11AD8971EC2}_is1"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion={#MyAppVersion}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}
VersionInfoDescription={#MyAppName} 安装程序
VersionInfoOriginalFilename=LANSyncBox_Setup.exe
DefaultDirName={autopf}\LANSyncBox
UsePreviousAppDir=yes
UsePreviousTasks=no
UsePreviousGroup=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=no
LicenseFile=LICENSE.txt
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
PrivilegesRequired=admin
OutputDir=dist
OutputBaseFilename=LANSyncBox_Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\icon.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "chinesesimp"; MessagesFile: "ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.CreateDesktopIcon=Create a desktop shortcut
english.AdditionalIcons=Additional shortcuts:
english.LaunchProgram=Run %1
chinesesimp.CreateDesktopIcon=创建桌面快捷方式
chinesesimp.AdditionalIcons=附加快捷方式:
chinesesimp.LaunchProgram=运行 %1
english.OldUninstallFailed=Failed to remove the old version. Setup stopped to avoid mixing old and new files. Please close any running instance of the app and run this installer again.
chinesesimp.OldUninstallFailed=卸载旧版本失败，安装已中止以避免新旧文件混用。请关闭正在运行的程序后重新运行本安装程序。

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
Type: files; Name: "{commondesktop}\LANSyncBox Pro.lnk"
Type: files; Name: "{commonprograms}\LANSyncBox Pro\LANSyncBox Pro.lnk"
Type: dirifempty; Name: "{commonprograms}\LANSyncBox Pro"

[Files]
Source: "{#MyAppSrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall

[Code]
const
  LegacyDirName = 'LANSyncBox Pro';
  LegacyExeName = 'LANSyncBox Pro.exe';
  TargetDirName = 'LANSyncBox';
  UninstallParams = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART';

var
  PreviousDir: String;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
begin
  if CurStep = ssPostInstall then
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM LANSyncBoxUpdater*', '',
         SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function NormalizedTarget(const Path: String): String;
begin
  Result := Path;
  if CompareText(ExtractFileName(Path), LegacyDirName) = 0 then
    Result := ExtractFilePath(Path) + TargetDirName;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectDir then
  begin
    if PreviousDir = '' then
      PreviousDir := RemoveBackslash(WizardForm.DirEdit.Text);
    WizardForm.DirEdit.Text := NormalizedTarget(WizardForm.DirEdit.Text);
  end;
end;

function QueryUninstaller(const RootKey: Integer; const SubKey: String): String;
var
  Value: String;
  P: Integer;
begin
  Result := '';
  if not RegQueryStringValue(RootKey, SubKey, 'UninstallString', Value) then Exit;
  Value := Trim(Value);
  if (Length(Value) > 1) and (Value[1] = '"') then
  begin
    P := Pos('"', Copy(Value, 2, Length(Value) - 1));
    if P > 0 then Value := Copy(Value, 2, P - 1);
  end
  else
  begin
    P := Pos(' ', Value);
    if P > 0 then Value := Copy(Value, 1, P - 1);
  end;
  Result := Value;
end;

function FindUninstallerInDir(const Dir: String): String;
var
  Candidate: String;
  I: Integer;
begin
  Result := '';
  for I := 0 to 99 do
  begin
    Candidate := Dir + '\unins' + Format('%.3d', [I]) + '.exe';
    if FileExists(Candidate) then Result := Candidate;
  end;
end;

function QueryAppUninstaller(const AppKey: String): String;
var
  Key: String;
begin
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + AppKey;
  Result := QueryUninstaller(HKLM, Key);
  if (Result = '') or not FileExists(Result) then
    Result := QueryUninstaller(HKLM32, Key);
end;

function FindUninstaller(const OldDir: String): String;
begin
  Result := QueryAppUninstaller('{#MyAppIdKey}');
  if (Result = '') or not FileExists(Result) then
    Result := FindUninstallerInDir(OldDir);
end;

function RemoveInstallation(const Dir, Uninstaller: String): Boolean;
var
  ResultCode, WaitCount: Integer;
begin
  Result := False;
  if not Exec(Uninstaller, UninstallParams, '', SW_HIDE, ewWaitUntilTerminated,
              ResultCode) then Exit;
  if ResultCode <> 0 then Exit;
  WaitCount := 0;
  while FileExists(Dir + '\{#MyAppExeName}') or
        FileExists(Dir + '\' + LegacyExeName) do
  begin
    Sleep(250);
    WaitCount := WaitCount + 1;
    if WaitCount >= 40 then Exit;
  end;
  Result := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  OldDir, Uninstaller: String;
  ResultCode: Integer;
begin
  Result := '';
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExeName}', '',
       SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM ' + LegacyExeName, '',
       SW_HIDE, ewWaitUntilTerminated, ResultCode);

  if PreviousDir <> '' then
    OldDir := PreviousDir
  else
    OldDir := RemoveBackslash(ExpandConstant('{app}'));
  if ExtractFileName(OldDir) = '' then Exit;

  Uninstaller := FindUninstaller(OldDir);
  if Uninstaller <> '' then
  begin
    if FileExists(ExtractFilePath(Uninstaller) + '{#MyAppExeName}') or
       FileExists(ExtractFilePath(Uninstaller) + LegacyExeName) then
    begin
      if not RemoveInstallation(RemoveBackslash(ExtractFilePath(Uninstaller)),
                                Uninstaller) then
      begin
        Result := ExpandConstant('{cm:OldUninstallFailed}');
        Exit;
      end;
    end;
  end;

  Uninstaller := QueryAppUninstaller('{#MyStandardAppIdKey}');
  if Uninstaller <> '' then
  begin
    if FileExists(ExtractFilePath(Uninstaller) + '{#MyAppExeName}') or
       FileExists(ExtractFilePath(Uninstaller) + LegacyExeName) then
    begin
      if not RemoveInstallation(RemoveBackslash(ExtractFilePath(Uninstaller)),
                                Uninstaller) then
      begin
        Result := ExpandConstant('{cm:OldUninstallFailed}');
        Exit;
      end;
    end;
  end;
end;
