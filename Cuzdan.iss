; Cüzdan — Inno Setup kurulum betiği
; Derlemek için:  python yap.py    (çıktı: dist_setup\CuzdanSetup-<sürüm>.exe)
;
; Sürüm ve exe yolu yap.py tarafından /D ile geçirilir; tek sürüm kaynağı
; cuzdan.py içindeki SURUM sabitidir. Aşağıdaki varsayılanlar yalnızca bu
; betik elle (ISCC Cuzdan.iss) derlendiğinde devreye girer.
;
; Kurulum felsefesi: STANDART WINDOWS KURULUMU.
;   * Program  -> C:\Program Files\Cuzdan\Cuzdan.exe  (diğer uygulamalar gibi)
;   * Masaüstü -> tüm kullanıcılar için küçük bir kısayol (.lnk)
;   * Program Ekle/Kaldır'da görünür, düzgün kaldırılır.
; Program Files'a yazmak yönetici hakkı gerektirir (UAC). Uygulama verisi her
; kullanıcının kendi %APPDATA%\Cuzdan klasöründedir ve kaldırmada SİLİNMEZ.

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
; Standart konum: Program Files\Cuzdan (x64'te 64-bit Program Files)
DefaultDirName={autopf}\Cuzdan
DefaultGroupName={#AppAdi}
; Eski sürümler masaüstüne kuruluyordu; o yolu HATIRLAMA, varsayılan her
; zaman Program Files olsun (aşağıdaki [InstallDelete] eski exe'yi temizler)
UsePreviousAppDir=no
; Program Files'a yazmak yönetici hakkı gerektirir
PrivilegesRequired=admin
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppAdi}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist_setup
OutputBaseFilename=CuzdanSetup-{#AppSurum}
SetupIconFile=cuzdan.ico
; Kurulum dosyasının kendi sürüm bilgisi (dosya özellikleri > Ayrıntılar)
VersionInfoVersion={#AppSurum}
VersionInfoProductName={#AppAdi}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "turkce"; MessagesFile: "compiler:Languages\Turkish.isl"

; Eski sürümler (1.4.x) programın kendisini doğrudan masaüstüne koyuyordu;
; yeni kurulum Program Files'a geçtiğinden masaüstünde kalan o exe artıklarını
; temizle — yoksa masaüstünde hem eski exe hem yeni kısayol kalırdı.
[InstallDelete]
Type: files; Name: "{commondesktop}\Cuzdan.exe"

[Files]
Source: "{#ExeKaynak}"; DestDir: "{app}"; DestName: "{#AppExe}"; Flags: ignoreversion

[Icons]
; Masaüstü kısayolu — tüm kullanıcılar için (kullanıcı baştan böyle istedi).
; Küçük bir .lnk'tir; 20 MB'lık exe Program Files'ta durur.
Name: "{commondesktop}\{#AppAdi}"; Filename: "{app}\{#AppExe}"

[Run]
; runasoriginaluser: kurulum yönetici olarak yükseldiğinden, sonda "çalıştır"
; işaretliyse uygulama YÜKSELTEN hesabın değil oturumdaki kullanıcının
; kimliğiyle açılmalı — yoksa veriler yanlış kullanıcının %APPDATA%'sına
; yazılırdı.
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppAdi}}"; \
    Flags: nowait postinstall skipifsilent runasoriginaluser
