; Windows installer for LumaDesk. Build it with build.ps1.
#ifndef Version
  #error Run build.ps1, which passes the version number.
#endif
#define Url "https://github.com/Vinay25sep/LumaDesk"

[Setup]
AppId={{6D0B6D5E-3C55-4B7B-9C0E-2F6A3B9A51C7}
AppName=LumaDesk
AppVersion={#Version}
AppVerName=LumaDesk {#Version}
AppPublisher=Vinay25sep
AppPublisherURL={#Url}
AppSupportURL={#Url}/issues
AppUpdatesURL={#Url}/releases
VersionInfoVersion={#Version}
DefaultDirName={autopf}\LumaDesk
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=LumaDesk-Setup-{#Version}
SetupIconFile=..\build\LumaDesk.ico
UninstallDisplayIcon={app}\LumaDesk.exe
UninstallDisplayName=LumaDesk
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
RestartApplications=no

[Tasks]
Name: autostart; Description: "Start the lights when I sign in to Windows"
Name: desktopicon; Description: "Add an icon to the desktop"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\LumaDesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\build\THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\LumaDesk"; Filename: "{app}\LumaDesk.exe"; Comment: "Control the lights behind your monitor"
Name: "{autodesktop}\LumaDesk"; Filename: "{app}\LumaDesk.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\LumaDesk.exe"; Parameters: "--autostart on"; Tasks: autostart; Flags: runasoriginaluser runhidden
Filename: "{app}\LumaDesk.exe"; Description: "Open LumaDesk now"; Flags: postinstall nowait skipifsilent

[Code]
const
  Api = 'http://127.0.0.1:47321/api/';
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
var
  DriverPage: TWizardPage;
  DriverText, DriverNote: TNewStaticText;
  CheckButton, InstallButton, LinkButton: TNewButton;
  DriverLink: String;

function Running: Boolean;
var Http: Variant; Answer: String;
begin
  Result := False;
  try
    Http := CreateOleObject('WinHttp.WinHttpRequest.5.1');
    Http.SetTimeouts(1000, 1000, 2000, 2000);
    Http.Open('GET', Api + 'info', False);
    Http.Send('');
    Answer := Http.ResponseText;
    Result := Pos('"LumaDesk"', Answer) > 0;
  except
  end;
end;

{ Ask LumaDesk to turn the lights off and close, then wait for it. }
procedure CloseLumaDesk;
var Http: Variant; I: Integer;
begin
  if not Running then Exit;
  try
    Http := CreateOleObject('WinHttp.WinHttpRequest.5.1');
    Http.Open('POST', Api + 'do', False);
    Http.SetRequestHeader('X-LumaDesk', '1');
    Http.Send('{"cmd":"quit"}');
  except
  end;
  for I := 1 to 20 do begin
    Sleep(500);
    if not Running then Break;
  end;
  Sleep(1500);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseLumaDesk;
  Result := '';
end;

{ LumaDesk.exe writes one line of text and, if there is one, the maker's page to a file. }
function AskLumaDesk(const What: String; var Code: Integer): Boolean;
var Lines: TArrayOfString; Name: String;
begin
  Name := ExpandConstant('{tmp}\driver.txt');
  DeleteFile(Name);
  Result := Exec(ExpandConstant('{app}\LumaDesk.exe'), What + ' "' + Name + '"', '', SW_HIDE, ewWaitUntilTerminated, Code)
    and LoadStringsFromFile(Name, Lines) and (GetArrayLength(Lines) > 0);
  if Result then begin
    DriverText.Caption := Lines[0];
    DriverLink := '';
    if GetArrayLength(Lines) > 1 then DriverLink := Lines[1];
  end else
    DriverText.Caption := 'The check did not finish. You can run it later from LumaDesk: click the label at the top of its window.';
end;

procedure Busy(On: Boolean);
begin
  CheckButton.Enabled := not On;
  InstallButton.Enabled := not On;
  LinkButton.Enabled := not On;
  WizardForm.NextButton.Enabled := not On;
end;

procedure CheckDriver(Sender: TObject);
var Code: Integer;
begin
  Busy(True);
  DriverText.Caption := 'Checking...';
  AskLumaDesk('--driver-check', Code);
  Log('Driver check: ' + IntToStr(Code) + ' ' + DriverText.Caption);
  InstallButton.Visible := Code = 11;
  LinkButton.Visible := (Code = 11) and (DriverLink <> '');
  if Code = 11 then
    DriverNote.Caption := 'Install driver gets it from Windows Update, where Microsoft checks and signs drivers. You need to be online.'
  else if Code = 0 then
    DriverNote.Caption := 'Nothing to do here. Click Next.'
  else
    DriverNote.Caption := 'You can also finish now and plug the controller in later. LumaDesk checks again by itself.';
  Busy(False);
end;

procedure InstallDriver(Sender: TObject);
var Code: Integer; Answer: String;
begin
  Busy(True);
  DriverText.Caption := 'Looking on Windows Update. This can take a few minutes...';
  DriverNote.Caption := '';
  AskLumaDesk('--driver-install', Code);
  Answer := DriverText.Caption;
  Log('Driver install: ' + IntToStr(Code) + ' ' + Answer);
  if Code = 0 then begin
    Sleep(3000);
    CheckDriver(nil);
  end else begin
    DriverText.Caption := Answer;
    Busy(False);
  end;
end;

procedure OpenLink(Sender: TObject);
var Code: Integer;
begin
  if Pos('https://', DriverLink) = 1 then
    ShellExecAsOriginalUser('open', DriverLink, '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

function AddButton(const Text: String; Left: Integer; Handler: TNotifyEvent): TNewButton;
begin
  Result := TNewButton.Create(DriverPage);
  Result.Parent := DriverPage.Surface;
  Result.Caption := Text;
  Result.Left := ScaleX(Left);
  Result.Top := ScaleY(70);
  Result.Width := ScaleX(125);
  Result.Height := ScaleY(26);
  Result.OnClick := Handler;
end;

procedure InitializeWizard;
begin
  DriverPage := CreateCustomPage(wpInstalling, 'Light controller', 'Checking that Windows can talk to your lights');
  DriverText := TNewStaticText.Create(DriverPage);
  DriverText.Parent := DriverPage.Surface;
  DriverText.AutoSize := False;
  DriverText.WordWrap := True;
  DriverText.SetBounds(0, 0, DriverPage.SurfaceWidth, ScaleY(60));
  DriverNote := TNewStaticText.Create(DriverPage);
  DriverNote.Parent := DriverPage.Surface;
  DriverNote.AutoSize := False;
  DriverNote.WordWrap := True;
  DriverNote.SetBounds(0, ScaleY(112), DriverPage.SurfaceWidth, ScaleY(60));
  CheckButton := AddButton('Check again', 0, @CheckDriver);
  InstallButton := AddButton('Install driver', 135, @InstallDriver);
  LinkButton := AddButton('Open maker''s page', 270, @OpenLink);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = DriverPage.ID then CheckDriver(nil);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var Value: String;
begin
  if CurUninstallStep = usUninstall then begin
    CloseLumaDesk;
    if RegQueryStringValue(HKCU, RunKey, 'LumaDesk', Value) and (Pos(Lowercase(ExpandConstant('{app}')), Lowercase(Value)) > 0) then
      RegDeleteValue(HKCU, RunKey, 'LumaDesk');
  end;
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
    if MsgBox('Do you also want to delete your LumaDesk settings and scenes?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then begin
      DelTree(ExpandConstant('{userappdata}\LumaDesk'), True, True, True);
      DelTree(ExpandConstant('{localappdata}\LumaDesk'), True, True, True);
    end;
end;
