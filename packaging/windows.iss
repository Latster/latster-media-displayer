#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\latster-media-displayer"
#endif
#ifndef IconFile
  #define IconFile "..\packaging\latster_logo.ico"
#endif

[Setup]
AppId={{8F64D4A2-3B9C-4E1D-9A7B-4C7A9E2B1F51}
AppName=Latster Media Displayer
AppVersion={#AppVersion}
AppPublisher=Latster
AppPublisherURL=https://github.com/Latster/latster-media-displayer
AppSupportURL=https://github.com/Latster/latster-media-displayer
DefaultDirName={localappdata}\Latster\Latster Media Displayer
DefaultGroupName=Latster Media Displayer
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ChangesAssociations=yes
OutputDir=..\dist
OutputBaseFilename=Latster-Media-Displayer-Setup-{#AppVersion}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\latster-media-displayer.exe
UninstallDisplayName=Latster Media Displayer
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Latster Media Displayer"; Filename: "{app}\latster-media-displayer.exe"
Name: "{autodesktop}\Latster Media Displayer"; Filename: "{app}\latster-media-displayer.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.latster"; ValueType: string; ValueName: ""; ValueData: "LatsterThemePack"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\LatsterThemePack"; ValueType: string; ValueName: ""; ValueData: "Latster Theme Pack"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\LatsterThemePack\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\latster-media-displayer.exe,0"
Root: HKA; Subkey: "Software\Classes\LatsterThemePack\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\latster-media-displayer.exe"" ""%1"""

[Run]
Filename: "{app}\latster-media-displayer.exe"; Description: "{cm:LaunchProgram,Latster Media Displayer}"; Flags: nowait postinstall skipifsilent
