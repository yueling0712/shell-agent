; Inno Setup 脚本：把 PyInstaller 打出来的 dist\Shell 目录做成 Windows 安装包。
; 本地编译： ISCC.exe build\installer.iss /DAppVersion=0.1.0
; CI 里由 .github/workflows/build-windows.yml 调用，版本号从 shell/config.py 读。

#define AppName "shell"
#define AppFullName "shell (shell agent)"
#define AppExe "Shell.exe"
#define RepoURL "https://github.com/yueling0712/shell-agent"

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
; AppId 决定“设置 → 应用”里的身份，升级时保持不变就一直覆盖安装同一个软件
AppId={{B1F0C6C4-3E77-4A2E-9A4E-2F5B7C9D1A10}
AppName={#AppFullName}
AppVersion={#AppVersion}
AppVerName={#AppFullName} {#AppVersion}
AppPublisher=yueling0712
AppPublisherURL={#RepoURL}
AppSupportURL={#RepoURL}/issues
AppUpdatesURL={#RepoURL}/releases/latest
VersionInfoVersion={#AppVersion}
VersionInfoDescription=shell 安装程序
VersionInfoProductName={#AppFullName}
VersionInfoProductVersion={#AppVersion}

; 装到当前用户的 %LOCALAPPDATA%\Programs\shell，不弹 UAC，不需要管理员
DefaultDirName={autopf}\shell
DefaultGroupName=shell
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

OutputDir=..\dist-installer
OutputBaseFilename=Shell-Setup-v{#AppVersion}
SetupIconFile=..\assets\shell.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppFullName}
CloseApplications=yes
RestartApplications=no

Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
MinVersion=10.0
DisableWelcomePage=no
ShowLanguageDialog=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务（可跳过）："

[Files]
; 整个 onedir 目录原样装进去（含 _internal 里的模型、语料、Python 运行时）
Source: "..\dist\Shell\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\shell"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"
Name: "{group}\卸载 shell"; Filename: "{uninstallexe}"
Name: "{autodesktop}\shell"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "现在启动 shell"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 只删程序目录，不碰 ~\ShellAgent\sessions 里的聊天记录
Type: filesandordirs; Name: "{app}\_internal"
