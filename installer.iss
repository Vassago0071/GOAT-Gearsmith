; ============================================================
; GOAT Gearsmith -- Inno Setup installer script
; 007-APPS
;
; Compiles the PyInstaller output in dist\GOATGearsmith into a
; single password-protected Windows installer.
;
; Requires Inno Setup 6: https://jrsoftware.org/isdl.php
; Build with build_installer.bat, or manually:
;     ISCC.exe installer.iss
; ============================================================

#define MyAppName "GOAT Gearsmith"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "007-APPS"
#define MyAppExeName "GOATGearsmith.exe"

[Setup]
AppId={{8F1B2C4A-9D3E-4E7F-B6A1-007APPS0001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=installer_output
OutputBaseFilename=GOATGearsmith_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

; --- password protection on the installer itself ---
Password=DJOctaVon
Encryption=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Everything PyInstaller produced, including the bundled mixxx-analyzer
Source: "dist\GOATGearsmith\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; clean up the analysis cache file if the app created one at runtime
Type: filesandordirs; Name: "{app}\*.music_organizer_cache.json"
