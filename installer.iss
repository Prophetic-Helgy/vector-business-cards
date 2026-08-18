; Inno Setup — «обычный» вариант: устанавливающий программу на ПК.
; Бренд: Vector Business Cards.
; Сборка:  build_setup.bat  (или:  "C:\Program Files (x86)\Inno Setup 7\ISCC.exe" installer.iss)
; Результат:  dist\VectorBusinessCards-1.1-setup.exe
; Исходник:  dist\VectorBusinessCards\  (onedir-сборка из build_exe.bat).
; Устанавливается per-user (без прав администратора): меню Пуск, ярлык на
; рабочем столе, деинсталлятор. Портативный вариант — VectorBusinessCards-1.1-portable.zip.

#define AppName "Vector Business Cards"
#define AppVersion "1.1"
#define AppExe "VectorBusinessCards.exe"

[Setup]
AppId={{7F3A9C21-6B4D-4E8A-9D5F-2C1E8B7A0D64}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Vector Business Cards
DefaultDirName={autopf}\VectorBusinessCards
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=VectorBusinessCards-{#AppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=lowest
SetupIconFile=logo.ico
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=yes

[Languages]
; В Inno Setup 7 английский встроен в компилятор (файла English.isl нет);
; установщик — на русском (язык приложения по умолчанию).
Name: "russian"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\VectorBusinessCards\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
