; Cüzdan — Inno Setup kurulum betiği
; Derlemek için:  python yap.py    (çıktı: dist_setup\CuzdanSetup-<sürüm>.exe)
;
; Sürüm ve exe yolu yap.py tarafından /D ile geçirilir; tek sürüm kaynağı
; cuzdan.py içindeki SURUM sabitidir. Aşağıdaki varsayılanlar yalnızca bu
; betik elle (ISCC Cuzdan.iss) derlendiğinde devreye girer.
;
; Kapsam: yalnızca geçerli kullanıcı (PrivilegesRequired=lowest) — yönetici
; şifresi istemez. Uygulama verisi zaten %APPDATA%\Cuzdan altında tutulduğu
; için bu kapsamla birebir uyumludur ve kaldırma sırasında SİLİNMEZ.

#define AppAdi     "Cüzdan"
#ifndef AppSurum
  #define AppSurum "0.0.0"
#endif
#ifndef ExeKaynak
  #define ExeKaynak "dist\Cuzdan.exe"
#endif
#define AppExe     "Cuzdan.exe"

[Setup]
; AppId kurulumu benzersiz tanımlar — sonraki sürümler bunu DEĞİŞTİRMEMELİ,
; yoksa yükseltme yerine ikinci bir kopya kurulur.
AppId={{7C4B1E92-3A6D-4F58-9B21-0E5D8A4C6F13}
AppName={#AppAdi}
AppVersion={#AppSurum}
AppVerName={#AppAdi} {#AppSurum}
; Kurulum masaüstüne yapılır — kullanıcı ayarlar ekranında değiştirebilir
; ama varsayılan hedef her kullanıcı için kendi Masaüstü'dür (per-user).
DefaultDirName={autodesktop}\Cuzdan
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
; Kurulum dosyasının kendi sürüm bilgisi (dosya özellikleri > Ayrıntılar)
VersionInfoVersion={#AppSurum}
VersionInfoProductName={#AppAdi}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Kurulum bittiğinde kullanıcıyı gereksiz yere bekletmemek için
DisableReadyPage=no
AllowNoIcons=yes

[Languages]
Name: "turkce"; MessagesFile: "compiler:Languages\Turkish.isl"

[Files]
Source: "{#ExeKaynak}"; DestDir: "{app}"; DestName: "{#AppExe}"; Flags: ignoreversion

; Uygulama zaten Masaüstü\Cuzdan\Cuzdan.exe olarak masaüstünde durduğu için
; ayrıca masaüstüne kısayol (.lnk) BIRAKMIYORUZ — istenmeyen "ikinci dosya"
; buydu. Başlat menüsü grubu kaldırma erişimi için kalıyor.
[Icons]
Name: "{group}\{#AppAdi}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppAdi}}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppAdi}}"; \
    Flags: nowait postinstall skipifsilent
