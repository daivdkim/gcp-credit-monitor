#ifndef MyAppVersion
  #define MyAppVersion "1.2.1"
#endif

#define MyAppName "GCP Credit Monitor"
#define MyAppPublisher "daivdkim"
#define MyAppURL "https://github.com/daivdkim/gcp-credit-monitor"
#define MyAppExeName "GCP-Credit-Monitor.exe"
#define MyAppMutex "Global\GCPCreditWidget_Singleton"
#define MyStartupFileName "GCPCreditWidget.vbs"

[Setup]
; Permanent AppId - do NOT change in future releases.
AppId={{8C4E2F9A-7B31-4D6E-9A15-3F8C1D5E2B74}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\GCPCreditMonitor
UsePreviousAppDir=no
DisableDirPage=yes
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
AppMutex={#MyAppMutex}
CloseApplications=no
OutputDir=..\dist
OutputBaseFilename=GCP-Credit-Monitor-v{#MyAppVersion}-setup
SetupIconFile=..\gcp_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
WizardImageFile=wizard-banner.bmp
WizardSmallImageFile=wizard-small.bmp
WizardImageStretch=yes
ShowLanguageDialog=auto
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoDescription={#MyAppName} Setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[CustomMessages]
english.LaunchApp=Launch GCP Credit Monitor
korean.LaunchApp=GCP Credit Monitor 실행
english.UpdateStartupPrompt=GCP Credit Monitor is already configured to start automatically from another executable:%n%n%1%n%nWould you like to update it to use the newly installed executable instead?
korean.UpdateStartupPrompt=GCP Credit Monitor가 다른 위치의 실행 파일로 자동 실행되도록 설정되어 있습니다:%n%n%1%n%n새로 설치한 실행 파일로 변경할까요?
english.DeleteSettingsPrompt=Do you also want to delete saved settings and WebView cache?%n%n%1%n%nService account key files will never be deleted.
korean.DeleteSettingsPrompt=저장된 설정과 WebView 캐시도 삭제할까요?%n%n%1%n%n서비스 계정 키 파일은 어떤 경우에도 삭제되지 않습니다.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent

[Code]
function ParseStartupTargetLine(const RawLine: String): String;
var
  Line, Val: String;
  EqPos, Q1, Q2: Integer;
begin
  Result := '';
  Line := Trim(RawLine);
  if (Length(Line) < 8) or (CompareText(Copy(Line, 1, 6), 'target') <> 0) then
    Exit;

  EqPos := Pos('=', Line);
  if EqPos <= 6 then
    Exit;

  Val := Trim(Copy(Line, EqPos + 1, Length(Line)));
  Q1 := Pos('"', Val);
  if Q1 <= 0 then
    Exit;

  Val := Copy(Val, Q1 + 1, Length(Val));
  Q2 := Length(Val);
  while (Q2 > 0) and (Val[Q2] <> '"') do
    Q2 := Q2 - 1;
  if Q2 <= 0 then
    Exit;

  Val := Copy(Val, 1, Q2 - 1);
  StringChangeEx(Val, '""', '"', True);
  Result := Trim(Val);
end;

function HasUtf16LeBom(const FilePath: String): Boolean;
var
  RawBytes: AnsiString;
begin
  Result := False;
  if LoadStringFromFile(FilePath, RawBytes) then
  begin
    Result := (Length(RawBytes) >= 2) and (Ord(RawBytes[1]) = $FF) and (Ord(RawBytes[2]) = $FE);
  end;
end;

function ExtractStartupTarget(const VbsPath: String): String;
var
  Lines: TArrayOfString;
  I: Integer;
  Parsed: String;
  Fso, Stream: Variant;
begin
  Result := '';
  if not FileExists(VbsPath) then
    Exit;

  if HasUtf16LeBom(VbsPath) then
  begin
    try
      Fso := CreateOleObject('Scripting.FileSystemObject');
      // ForReading = 1, Create = False, TristateTrue = -1 (Unicode / UTF-16 LE).
      Stream := Fso.OpenTextFile(VbsPath, 1, False, -1);
      try
        while not Stream.AtEndOfStream do
        begin
          Parsed := ParseStartupTargetLine(String(Stream.ReadLine));
          if Parsed <> '' then
          begin
            Result := Parsed;
            Exit;
          end;
        end;
      finally
        Stream.Close;
      end;
    except
      Result := '';
    end;
    Exit;
  end;

  // Fallback for UTF-8 (with or without BOM) and legacy ANSI/CP949 startup files.
  if not LoadStringsFromFile(VbsPath, Lines) then
    Exit;

  for I := 0 to GetArrayLength(Lines) - 1 do
  begin
    Parsed := ParseStartupTargetLine(Lines[I]);
    if Parsed <> '' then
    begin
      Result := Parsed;
      Exit;
    end;
  end;
end;

function WriteStartupVbsUtf16(const VbsPath, TargetExe: String): Boolean;
var
  EscapedTarget, Content: String;
  Fso, Stream: Variant;
begin
  Result := False;
  EscapedTarget := TargetExe;
  StringChangeEx(EscapedTarget, '"', '""', True);
  Content :=
    'Option Explicit' + #13#10 +
    'Dim shell, fso, target' + #13#10 +
    'target = "' + EscapedTarget + '"' + #13#10 +
    'Set fso = CreateObject("Scripting.FileSystemObject")' + #13#10 +
    'If fso.FileExists(target) Then' + #13#10 +
    '  Set shell = CreateObject("WScript.Shell")' + #13#10 +
    '  shell.Run """" & target & """", 0, False' + #13#10 +
    'End If' + #13#10;
  try
    Fso := CreateOleObject('Scripting.FileSystemObject');
    // Third parameter True writes UTF-16 LE with BOM for Korean path compatibility.
    Stream := Fso.CreateTextFile(VbsPath, True, True);
    Stream.Write(Content);
    Stream.Close;
    Result := True;
  except
    Result := False;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  StartupPath, ExistingTarget, InstalledExe, Msg: String;
begin
  if CurStep <> ssPostInstall then
    Exit;

  // Never create a startup entry if one does not already exist.
  StartupPath := ExpandConstant('{userstartup}\{#MyStartupFileName}');
  if not FileExists(StartupPath) then
    Exit;

  ExistingTarget := ExtractStartupTarget(StartupPath);
  if ExistingTarget = '' then
    Exit;

  InstalledExe := ExpandConstant('{app}\{#MyAppExeName}');

  // Only prompt when the existing startup entry points to a different .exe.
  if (CompareText(ExtractFileExt(ExistingTarget), '.exe') = 0) and
     (CompareText(ExistingTarget, InstalledExe) <> 0) then
  begin
    if not WizardSilent then
    begin
      Msg := FmtMessage(CustomMessage('UpdateStartupPrompt'), [ExistingTarget]);
      if MsgBox(Msg, mbConfirmation, MB_YESNO or MB_DEFBUTTON1) = IDYES then
        WriteStartupVbsUtf16(StartupPath, InstalledExe);
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  StartupPath, ExistingTarget, InstalledExe, DataDir, Msg: String;
begin
  if CurUninstallStep <> usPostUninstall then
    Exit;

  // Remove startup entry ONLY if it points to this installation's exe.
  StartupPath := ExpandConstant('{userstartup}\{#MyStartupFileName}');
  if FileExists(StartupPath) then
  begin
    ExistingTarget := ExtractStartupTarget(StartupPath);
    InstalledExe := ExpandConstant('{app}\{#MyAppExeName}');
    if CompareText(ExistingTarget, InstalledExe) = 0 then
      DeleteFile(StartupPath);
  end;

  // Ask whether to delete settings and WebView cache (default: Keep).
  // Never delete service account key files.
  DataDir := ExpandConstant('{localappdata}\GCPCreditMonitor');
  if DirExists(DataDir) and (not UninstallSilent) then
  begin
    Msg := FmtMessage(CustomMessage('DeleteSettingsPrompt'), [DataDir]);
    if MsgBox(Msg, mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DeleteFile(DataDir + '\config.json');
      DelTree(DataDir + '\.webview_cache', True, True, True);
      // RemoveDir only succeeds if the folder is completely empty.
      RemoveDir(DataDir);
    end;
  end;
end;
