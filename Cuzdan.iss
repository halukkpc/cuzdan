; Cüzdan — Inno Setup kurulum betiği
; Derlemek için:  ISCC.exe Cuzdan.iss    (çıktı: dist_setup\CuzdanSetup-<sürüm>.exe)
;
; Kapsam: yalnızca geçerli kullanıcı (PrivilegesRequired=lowest) — yönetici
; şifresi istemez. Uygulama verisi zaten %APPDATA%\Cuzdan altında tutulduğu
; için bu kapsamla birebir uyumludur ve kaldırma sırasında SİLİNMEZ.

#define AppAdi     "Cüzdan"
#define AppSurum   "1.0.0"
#define AppExe     "Cuzdan.exe"

[Setup]
; AppId kurulumu benzersiz tanımlar — sonraki sürümler bunu DEĞİŞTİRMEMELİ,
; yoksa yükseltme yerine ikinci bir kopya kurulur.
AppId={{7C4B1E92-3A6D-4F58-9B21-0E5D8A4C6F13}
AppName={#AppAdi}
AppVersion={#AppSurum}
AppVerName={#AppAdi} {#AppSurum}
DefaultDirName={autopf}\Cuzdan
DefaultGroupName={#AppAdi}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist_setup
OutputBaseFilename=CuzdanSetup-{#AppSurum}
SetupIconFile=cuzdan.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppAdi}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Kurulum bittiğinde kullanıcıyı gereksiz yere bekletmemek için
DisableReadyPage=no
AllowNoIcons=yes

[Languages]
Name: "turkce"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; \
    GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "Cuzdan.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppAdi}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppAdi}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppAdi}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppAdi}}"; \
    Flags: nowait postinstall skipifsilent
