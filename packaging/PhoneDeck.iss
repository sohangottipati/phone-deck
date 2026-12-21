; Inno Setup script for Phone Deck. Built by packaging/build.py:
;   ISCC.exe /DMyVersion=1.2.0 packaging\PhoneDeck.iss
; Installs for the current user only (no admin prompt) into
; %LOCALAPPDATA%\Programs\Phone Deck. Settings stay in %APPDATA%\PhoneDeck.

#ifndef MyVersion
  #define MyVersion "0.0.0"
#endif

[Setup]
AppId={{6F3A9C2E-5B7D-4E8A-9C1F-2D4B6A8E0F13}
AppName=Phone Deck
AppVersion={#MyVersion}
AppVerName=Phone Deck {#MyVersion}
AppPublisher=Sohan Gottipati
AppPublisherURL=https://sohan.website/deck/download
AppSupportURL=https://github.com/sohangottipati/phone-deck
AppUpdatesURL=https://github.com/sohangottipati/phone-deck/releases
VersionInfoVersion={#MyVersion}
VersionInfoProductName=Phone Deck
VersionInfoDescription=Phone Deck installer
DefaultDirName={localappdata}\Programs\Phone Deck
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PhoneDeckSetup
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\PhoneDeck.exe
UninstallDisplayName=Phone Deck
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
; start each update from a clean app folder
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\PhoneDeck\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Phone Deck"; Filename: "{app}\PhoneDeck.exe"
Name: "{autodesktop}\Phone Deck"; Filename: "{app}\PhoneDeck.exe"; Tasks: desktopicon

[Run]
; normal install: a "Launch Phone Deck" checkbox on the last page
Filename: "{app}\PhoneDeck.exe"; Description: "Launch Phone Deck"; Flags: nowait postinstall skipifsilent
; silent install (the in-app updater): start it again by itself
Filename: "{app}\PhoneDeck.exe"; Flags: nowait; Check: WizardSilent
