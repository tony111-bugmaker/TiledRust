; 铁锈地图编辑器 —— 中文安装包编译脚本（Inno Setup 6）
; 编译命令：
;   "<ISCC.exe路径>" "制作安装包.iss"
; 产物：发行版\铁锈地图编辑器_安装包_v1.0.5.exe

#define MyAppName "铁锈地图编辑器"
#define MyAppVersion "1.0.5"
#define MyAppPublisher "TiledRust"
#define MyAppExeName "铁锈地图编辑器.exe"
#define MyAppURL "https://github.com/tony111-bugmaker/TiledRust"

[Setup]
AppId={{8F3C2A7E-6B41-4D9E-9A55-1C7E4B2D0F13}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
; 精简向导页：跳过欢迎/选目录/开始菜单文件夹/准备安装
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
; 默认安装给所有用户，不弹权限选择页
PrivilegesRequired=admin
; 左上角 logo（向导小图 + 安装包文件图标）
WizardSmallImageFile=logo\logo-128.png
SetupIconFile=logo\logo.ico
OutputDir=发行版
OutputBaseFilename=铁锈地图编辑器_安装包_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; 语言：简体中文语言包（compiler:Languages\ChineseSimplified.isl）
; 字体用系统默认（微软雅黑），Inno Setup 6 不支持自定义 DialogFontName 指令
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "startmenuicon"; Description: "创建开始菜单快捷方式"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; 主程序（onedir 版 exe + _internal 运行时）
Source: "build\installer_payload\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\installer_payload\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
; 配置：用户可编辑，升级时保留用户修改（onlyifdoesntexist）
Source: "build\installer_payload\config\*"; DestDir: "{app}\config"; Flags: onlyifdoesntexist recursesubdirs createallsubdirs
; 示例图片
Source: "build\installer_payload\examples\*"; DestDir: "{app}\examples"; Flags: ignoreversion recursesubdirs createallsubdirs
; 连接 AI 教程（用户可编辑，升级时保留用户修改）
Source: "build\installer_payload\连接AI教程.md"; DestDir: "{app}"; Flags: onlyifdoesntexist

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startmenuicon
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"; Tasks: startmenuicon
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  InstallDirPage: TInputDirWizardPage;
  UndoBtn: TNewButton;

procedure UndoBtnClick(Sender: TObject);
var
  RC: Integer;
  AppDir: String;
begin
  if MsgBox('确定要撤销安装吗？将删除已安装的程序文件和“铁锈地图编辑器”文件夹。',
            mbConfirmation, MB_YESNO) = IDNO then
    Exit;

  if FileExists(ExpandConstant('{uninstallexe}')) then
  begin
    if Exec(ExpandConstant('{uninstallexe}'), '/SILENT /SUPPRESSMSGBOXES /NORESTART',
            '', SW_HIDE, ewWaitUntilTerminated, RC) then
    begin
      AppDir := ExpandConstant('{app}');
      if DirExists(AppDir) then
        DelTree(AppDir, True, True, True);
      MsgBox('已撤销安装，安装文件夹已删除。', mbInformation, MB_OK);
      UndoBtn.Enabled := False;
    end
    else
      MsgBox('撤销安装失败：' + SysErrorMessage(RC), mbError, MB_OK);
  end
  else
    MsgBox('找不到卸载程序，无法撤销安装。', mbError, MB_OK);
end;

procedure InitializeWizard;
begin
  { 第一页（附加任务）后面插入“选择安装地址”页：选父目录，程序装进其子文件夹 }
  InstallDirPage := CreateInputDirPage(wpSelectTasks,
    '选择安装地址',
    '请选择安装位置。安装程序会在该位置下创建“铁锈地图编辑器”文件夹，并把程序安装到其中。',
    '安装地址:', False, SetupMessage(msgNewFolderName));
  InstallDirPage.Add('');
  InstallDirPage.Values[0] := ExpandConstant('{autopf}');
  WizardForm.DirEdit.Text := AddBackslash(InstallDirPage.Values[0]) + '{#MyAppName}';

  { 最后一页（安装完成）加“撤销安装”按钮 }
  UndoBtn := TNewButton.Create(WizardForm.FinishedPage);
  UndoBtn.Parent := WizardForm.FinishedPage;
  UndoBtn.Caption := '撤销安装';
  UndoBtn.Width := ScaleX(110);
  UndoBtn.Height := ScaleY(28);
  UndoBtn.OnClick := @UndoBtnClick;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = InstallDirPage.ID then
  begin
    if Trim(InstallDirPage.Values[0]) = '' then
    begin
      MsgBox('请选择安装地址。', mbError, MB_OK);
      Result := False;
      Exit;
    end;
    WizardForm.DirEdit.Text := AddBackslash(InstallDirPage.Values[0]) + '{#MyAppName}';
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpFinished then
  begin
    UndoBtn.Left := WizardForm.FinishedPage.ClientWidth - UndoBtn.Width - ScaleX(16);
    UndoBtn.Top := WizardForm.FinishedPage.ClientHeight - UndoBtn.Height - ScaleY(16);
  end;
end;
