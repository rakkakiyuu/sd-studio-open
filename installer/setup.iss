; External version and internal update build are stored separately, and large weights are verified per file during installation and download.
#ifndef StageDir
  #error StageDir is required
#endif
#ifndef OutputDir
  #error OutputDir is required
#endif

#ifndef InternalBuild
  #define InternalBuild "1.8.184"
#endif

[Setup]
AppId={{5683ED87-247A-41C4-A810-4E40FC576DB9}
AppName=SD Studio
AppVersion=1.0.10
AppVerName=SD Studio 1.0.10
AppPublisher=SD Studio
VersionInfoVersion=1.0.10.46
VersionInfoDescription=SD Studio 1.0.10 - internal build {#InternalBuild}
DefaultDirName={code:DefaultDirectory}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CreateUninstallRegKey=no
UninstallFilesDir={app}\installer
UninstallDisplayIcon={app}\client\assets\tray.ico
OutputDir={#OutputDir}
OutputBaseFilename=SD-Studio-1.0.10-Core
SetupIconFile={#StageDir}\client\assets\tray.ico
WizardStyle=modern
WizardSizePercent=110
ShowLanguageDialog=yes
LanguageDetectionMethod=none
UsePreviousLanguage=no
UsePreviousAppDir=no
Compression=lzma2/fast
LZMADictionarySize=1024
LZMANumBlockThreads=4
LZMAUseSeparateProcess=yes
SolidCompression=yes
CloseApplications=no
RestartApplications=no
ExtraDiskSpaceRequired=0
MinVersion=10.0
AllowNoIcons=yes
DisableReadyMemo=no

[Languages]
Name: en; MessagesFile: compiler:Default.isl
Name: zh; MessagesFile: compiler:Languages\ChineseSimplified.isl
Name: ja; MessagesFile: compiler:Languages\Japanese.isl

[Types]
Name: required; Description: {cm:RequiredOnly}
Name: full; Description: {cm:AllModels}
Name: custom; Description: {cm:CustomModels}; Flags: iscustom

[Components]
Name: core; Description: {cm:Core}; Types: required full custom; Flags: fixed
Name: ill; Description: Illustrious XL v0.1; Types: full
Name: noob; Description: NoobAI XL Epsilon 1.1; Types: full
Name: pony_v6_xl; Description: Pony Diffusion V6 XL; Types: full
Name: animabase; Description: Anima Base v1.0; Types: full
Name: animatrobo; Description: Anima Turbo v1.1; Types: full
Name: moss_image_sft; Description: MOSS-Image SFT INT8; Types: full
Name: upscale_builtin; Description: RealESRGAN x4plus anime 6B; Types: full
Name: face_detector; Description: {cm:FaceDetector}; Types: full
Name: hand_detector; Description: {cm:HandDetector}; Types: full

[CustomMessages]
en.FaceDetector=Face detection
zh.FaceDetector=面部检测
ja.FaceDetector=顔検出
en.HandDetector=Hand detection
zh.HandDetector=手部检测
ja.HandDetector=手検出
en.RequiredOnly=Program modules only
zh.RequiredOnly=只装程序模块
ja.RequiredOnly=プログラムのみ
en.AllModels=All optional models
zh.AllModels=全部可选模型
ja.AllModels=すべての追加モデル
en.CustomModels=Choose models
zh.CustomModels=自选模型
ja.CustomModels=モデルを選択
en.Core=SD Studio + Illustrious XL v0.1 + required auxiliary models
zh.Core=SD Studio、Illustrious XL v0.1 及必要辅助模型
ja.Core=SD Studio、Illustrious XL v0.1 と必須補助モデル
en.DownloadTitle=Online model downloads
zh.DownloadTitle=联网下载模型
ja.DownloadTitle=モデルのオンライン取得
en.DownloadDescription=Runtime files are installed automatically. Model downloads follow your selection.
zh.DownloadDescription=自动安装运行组件，模型按勾选项下载。
ja.DownloadDescription=実行環境を自動で導入します。モデルは選択に従います。
en.DownloadInfo=Public HTTPS downloads are checked against pinned SHA-256 hashes. Anima and MOSS-Image selections include their text encoder and VAE.
zh.DownloadInfo=公开 HTTPS 下载按固定 SHA-256 校验。选择 Anima 或 MOSS-Image 时会一并下载对应的文本编码器和 VAE。
ja.DownloadInfo=公開 HTTPS から取得し SHA-256 を検証します。Anima または MOSS-Image を選ぶと対応するテキストエンコーダーと VAE も取得します。
en.Downloading=Downloading %1
zh.Downloading=正在下载 %1
ja.Downloading=%1 をダウンロード中
en.Verifying=Verifying %1
zh.Verifying=正在校验 %1
ja.Verifying=%1 を検証中
en.DownloadFailed=A model download or SHA-256 check failed. Check the network or public mirror availability, then Retry. Download progress is preserved. Cancel will leave incomplete setup clearly marked.
zh.DownloadFailed=模型下载或 SHA-256 校验失败。请检查网络或公开镜像是否可用后重试，下载断点已保留。取消将保留未完成安装标记。
ja.DownloadFailed=モデルの取得または SHA-256 検証に失敗しました。接続や公開ミラーの状態を確認して再試行してください。取得済みデータは保持されます。中止すると未完了の印が残ります。
en.CreateShortcut=Create a desktop shortcut
zh.CreateShortcut=创建桌面快捷方式
ja.CreateShortcut=デスクトップにショートカットを作成
en.OpenApp=Open SD Studio
zh.OpenApp=打开 SD Studio
ja.OpenApp=SD Studio を開く
en.Downgrade=This directory contains a newer internal build. Downgrade installation is blocked. Choose another directory.
zh.Downgrade=此目录中的内部版本更新，已阻止降级安装。请选择其他目录。
ja.Downgrade=このフォルダーには新しい内部ビルドがあります。旧版への変更はできません。別のフォルダーを選択してください。
en.UnknownDirectory=This directory is not a recognized SD Studio installation. Choose a dedicated empty directory.
zh.UnknownDirectory=此目录不是可识别的 SD Studio 安装，请选择专用空目录。
ja.UnknownDirectory=SD Studio のインストール先として認識できません。専用の空フォルダーを選択してください。
en.CloseRunning=Close SD Studio and its backend before upgrading this directory. Active jobs will not be interrupted automatically.
zh.CloseRunning=升级此目录前请先关闭 SD Studio 和后端；安装器不会自动打断出图任务。
ja.CloseRunning=更新前に SD Studio とバックエンドを終了してください。生成中の処理は自動で中断しません。
en.NeedSpace=The selected installation needs at least %1 GiB of available disk space.
zh.NeedSpace=所选安装内容至少需要 %1 GiB 可用磁盘空间。
ja.NeedSpace=選択した内容のインストールには、少なくとも %1 GiB の空き容量が必要です。
en.Stopping=Stopping download. Progress will be kept for Retry.
zh.Stopping=正在停止下载，断点将保留以供重试。
ja.Stopping=ダウンロードを停止しています。再試行用に取得済みデータを保持します。

[Files]
#include FilesInclude

[Run]
Filename: "{app}\comfyui\ComfyUI_windows_portable\python_embeded\pythonw.exe"; Parameters: "-I ""{app}\installer\installer_support.py"" shortcut --root ""{app}"""; Description: "{cm:CreateShortcut}"; Flags: postinstall runhidden skipifsilent unchecked
Filename: "{app}\comfyui\ComfyUI_windows_portable\python_embeded\pythonw.exe"; Parameters: "-I ""{app}\portable.py"""; Description: "{cm:OpenApp}"; Flags: postinstall nowait skipifsilent unchecked

[InstallDelete]
Type: files; Name: "{app}\README.md"
Type: files; Name: "{app}\README.zh-CN.md"
Type: files; Name: "{app}\README.ja-JP.md"

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\installer\finish_setup.ps1"" -Root ""{app}"" -Remove"; Flags: runhidden skipifdoesntexist

[UninstallDelete]
Type: files; Name: "{app}\installer\install-options.json"
Type: files; Name: "{app}\installer\uninstall-request.json"
Type: dirifempty; Name: "{app}\installer"

[Code]
var
  NetworkPage: TOutputMsgWizardPage;
  Downloading, CancelRequested: Boolean;
  CleanupScript: String;

function SplitString(S, Separator: String): TArrayOfString;
var P, Count: Integer;
begin
  SetArrayLength(Result,0); Count:=0;
  repeat
    P:=Pos(Separator,S); SetArrayLength(Result,Count+1);
    if P=0 then begin Result[Count]:=S; Break; end;
    Result[Count]:=Copy(S,1,P-1); Delete(S,1,P+Length(Separator)-1); Count:=Count+1;
  until False;
end;

function OpenProcess(Access: LongWord; Inherit: Boolean; PID: LongWord): THandle;
external 'OpenProcess@kernel32.dll stdcall';
function QueryFullProcessImageName(Handle: THandle; Flags: LongWord; Name: String; var Size: LongWord): Boolean;
external 'QueryFullProcessImageNameW@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
external 'CloseHandle@kernel32.dll stdcall';

function LiveInstallationPID(FileName: String): Boolean;
var Text: AnsiString; Image: String; PID, Size: LongWord; Handle: THandle;
begin
  Result := False;
  if not LoadStringFromFile(FileName, Text) then Exit;
  PID := StrToIntDef(Trim(Text), 0); if PID=0 then Exit;
  Handle := OpenProcess($1000, False, PID); if Handle=0 then Exit;
  try
    Size := 32768; SetLength(Image, Size);
    if QueryFullProcessImageName(Handle, 0, Image, Size) then begin
      SetLength(Image, Size);
      Result := Pos(Lowercase(AddBackslash(ExpandConstant('{app}'))), Lowercase(Image))=1;
    end;
  finally
    CloseHandle(Handle);
  end;
end;

function DefaultDirectory(Param: String): String;
begin
  Result := ExpandConstant('{localappdata}\Programs\SD Studio');
end;

function InternalCompare(A, B: String): Integer;
var AA, BB: TArrayOfString; I, AV, BV: Integer;
begin
  AA := SplitString(Trim(A), '.'); BB := SplitString(Trim(B), '.'); Result := 0;
  for I := 0 to 2 do begin
    AV := 0; BV := 0;
    if I < GetArrayLength(AA) then AV := StrToIntDef(AA[I], 0);
    if I < GetArrayLength(BB) then BV := StrToIntDef(BB[I], 0);
    if AV > BV then begin Result := 1; Exit; end;
    if AV < BV then begin Result := -1; Exit; end;
  end;
end;

function ExistingBuild: String;
var S: AnsiString; Line: String; Lines: TArrayOfString; I, P: Integer;
begin
  Result := '';
  if LoadStringFromFile(ExpandConstant('{app}\installed-build.txt'), S) then begin Result := Trim(S); Exit; end;
  if LoadStringFromFile(ExpandConstant('{app}\client\client_version.py'), S) then begin
    Lines := SplitString(S, #10);
    for I := 0 to GetArrayLength(Lines)-1 do begin
      Line := Trim(Lines[I]);
      if Pos('CLIENT_VERSION = "', Line) = 1 then begin
        Line := Copy(Line, 19, Length(Line)); P := Pos('"', Line);
        if P > 0 then Result := Copy(Line, 1, P-1);
        Exit;
      end;
    end;
  end;
end;

function JsonQuote(S: String): String;
begin
  StringChangeEx(S, '\', '\\', True); StringChangeEx(S, '"', '\"', True);
  StringChangeEx(S, #13, '', True); StringChangeEx(S, #10, '', True);
  Result := '"' + S + '"';
end;

function SelectionJson: String;
var Parts: String;
begin
  Parts := '"core"';
  if WizardIsComponentSelected('ill') then Parts := Parts + ',"ill"';
  if WizardIsComponentSelected('noob') then Parts := Parts + ',"noob"';
  if WizardIsComponentSelected('pony_v6_xl') then Parts := Parts + ',"pony-v6-xl"';
  if WizardIsComponentSelected('animabase') then Parts := Parts + ',"animabase"';
  if WizardIsComponentSelected('animatrobo') then Parts := Parts + ',"animatrobo"';
  if WizardIsComponentSelected('moss_image_sft') then Parts := Parts + ',"moss-image-sft"';
  Result := '{"language":'+JsonQuote(ActiveLanguage)+',"components":['+Parts+']}';
end;

procedure DownloadLog(const S: String; const Error, FirstLine: Boolean);
var Pieces: TArrayOfString;
begin
  if Pos('PROGRESS|', S)=1 then begin
    Pieces := SplitString(S, '|');
    if GetArrayLength(Pieces)=3 then begin
      WizardForm.StatusLabel.Caption := FmtMessage(CustomMessage('Downloading'), [Pieces[1]]);
      WizardForm.FilenameLabel.Caption := Pieces[2]+'%';
      WizardForm.ProgressGauge.Position := StrToIntDef(Pieces[2],0);
    end;
  end;
  if Pos('STATUS|hashing|', S)=1 then begin
    Pieces := SplitString(S, '|');
    if GetArrayLength(Pieces)=3 then WizardForm.StatusLabel.Caption := FmtMessage(CustomMessage('Verifying'), [Pieces[2]]);
  end;
end;

procedure InitializeWizard;
begin
  NetworkPage := CreateOutputMsgPage(wpSelectComponents, CustomMessage('DownloadTitle'), CustomMessage('DownloadDescription'), CustomMessage('DownloadInfo'));
end;

procedure CancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  if Downloading then begin
    CancelRequested:=True; Cancel:=False; Confirm:=False;
    SaveStringToFile(ExpandConstant('{tmp}\sd-studio-cancel'),'cancel',False);
    WizardForm.StatusLabel.Caption:=CustomMessage('Stopping');
    WizardForm.CancelButton.Enabled:=False;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var OldBuild: String; Product: AnsiString; Found: TFindRec; Occupied: Boolean; Free, Total, Needed: Int64;
begin
  Result := ''; OldBuild := ExistingBuild;
  if LoadStringFromFile(ExpandConstant('{app}\installed-product.txt'), Product) and (Trim(Product)<>'sd-studio') then begin Result := CustomMessage('UnknownDirectory'); Exit; end;
  Occupied := False;
  if FindFirst(ExpandConstant('{app}\*'), Found) then begin
    try
      repeat
        if (Found.Name<>'.') and (Found.Name<>'..') then Occupied := True;
      until not FindNext(Found);
    finally FindClose(Found); end;
  end;
  if Occupied and (OldBuild='') and not FileExists(ExpandConstant('{app}\INSTALLATION-INCOMPLETE')) then begin Result := CustomMessage('UnknownDirectory'); Exit; end;
  if (OldBuild <> '') and (InternalCompare(OldBuild, '{#InternalBuild}') > 0) then Result := CustomMessage('Downgrade');
  if LiveInstallationPID(ExpandConstant('{app}\client\data\logs\client.pid')) or LiveInstallationPID(ExpandConstant('{app}\client\data\logs\webui.pid')) then
    Result := CustomMessage('CloseRunning');
  Needed := 18000000000;
  if WizardIsComponentSelected('ill') then Needed := Needed+6938040760;
  if ExpandConstant('{param:COREONLY|0}')='1' then Needed := 10000000000;
  if WizardIsComponentSelected('noob') then Needed := Needed+7105349958;
  if WizardIsComponentSelected('pony_v6_xl') then Needed := Needed+6938041050;
  if WizardIsComponentSelected('animabase') then Needed := Needed+4182218328;
  if WizardIsComponentSelected('animatrobo') then Needed := Needed+4182230656;
  if WizardIsComponentSelected('animabase') or WizardIsComponentSelected('animatrobo') then Needed := Needed+1445941342;
  if WizardIsComponentSelected('moss_image_sft') then Needed := Needed+13006811386;
  if GetSpaceOnDisk64(ExtractFileDrive(ExpandConstant('{app}')), Free, Total) and (Free < Needed) then
    Result := FmtMessage(CustomMessage('NeedSpace'), [IntToStr((Needed div 1073741824)+1)]);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var Code, Choice: Integer; Params, Config, Cache: String; Success: Boolean;
begin
  if CurStep = ssInstall then begin
    ForceDirectories(ExpandConstant('{app}'));
    SaveStringToFile(ExpandConstant('{app}\INSTALLATION-INCOMPLETE'), 'Retry this installer to finish setup.', False);
  end;
  if CurStep = ssPostInstall then begin
    if ExpandConstant('{param:COREONLY|0}')='1' then begin
      SaveStringToFile(ExpandConstant('{app}\INSTALLATION-INCOMPLETE'), 'Retry this installer to finish downloads.', False);
      Exit;
    end;
    Config := ExpandConstant('{tmp}\sd-studio-selection.json');
    SaveStringToFile(ExpandConstant('{app}\INSTALLATION-INCOMPLETE'), 'Retry this installer to finish setup.', False);
    Cache := ExpandConstant('{param:CACHE|}');
    repeat
      SaveStringToFile(Config, SelectionJson, False);
      Params := '-B -I "'+ExpandConstant('{app}\installer\installer_support.py')+'" install --embedded-runtime --root "'+ExpandConstant('{app}')+'" --selection "'+Config+'" --cancel-file "'+ExpandConstant('{tmp}\sd-studio-cancel')+'"';
      if Cache <> '' then Params := Params+' --cache "'+Cache+'"';
      Downloading:=True;
      try
        Success := ExecAndLogOutput(ExpandConstant('{app}\comfyui\ComfyUI_windows_portable\python_embeded\python.exe'), Params, ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code, @DownloadLog) and (Code=0);
      finally Downloading:=False; end;
      if CancelRequested then Abort;
      if Success then Break;
      DeleteFile(Config);
      Choice := MsgBox(CustomMessage('DownloadFailed'), mbError, MB_RETRYCANCEL);
      if Choice <> IDRETRY then RaiseException(CustomMessage('DownloadFailed'));
    until False;
    DeleteFile(Config);
    DeleteFile(ExpandConstant('{app}\INSTALLATION-INCOMPLETE'));
  end;
end;

function InitializeUninstall(): Boolean;
begin
  CleanupScript := ExpandConstant('{tmp}\sd-studio-uninstall-cleanup.ps1');
  Result := FileCopy(ExpandConstant('{app}\installer\uninstall_cleanup.ps1'), CleanupScript, False);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var Code: Integer; Params, RequestId, Completion: String;
begin
  if (CurUninstallStep=usUninstall) or (CurUninstallStep=usPostUninstall) then begin
    Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "'+CleanupScript+'" -Root "'+ExpandConstant('{app}')+'"';
    if CurUninstallStep=usUninstall then begin
      RequestId := ExpandConstant('{param:REQUESTID|}');
      if RequestId<>'' then Params := Params+' -RequestId "'+RequestId+'"';
    end else Params := Params+' -DataOnly';
    if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params,
      ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, Code) or (Code<>0) then
      RaiseException('Selected files could not be removed. Close SD Studio and retry.');
    if CurUninstallStep=usPostUninstall then begin
      RemoveDir(ExpandConstant('{app}\installer'));
      Completion := ExpandConstant('{param:COMPLETIONFILE|}');
      if (Completion<>'') and (ExtractFileName(Completion)='sd-studio-uninstall.done') and not FileExists(Completion) then
        SaveStringToFile(Completion,'0',False);
      DeleteFile(CleanupScript);
    end;
  end;
end;
