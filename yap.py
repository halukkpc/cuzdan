# -*- coding: utf-8 -*-
"""Cüzdan derleme betiği: testler → exe → kurulum dosyası.

Kullanım:
    python yap.py               # testleri çalıştır, exe ve kurulumu üret
    python yap.py --sadece-exe  # kurulum adımını atla
    python yap.py --testsiz     # testleri atla (önerilmez)

Sürümün tek kaynağı cuzdan.py içindeki SURUM sabitidir; hem exe'nin dosya
bilgisine hem de kurulum dosyasının adına buradan geçirilir — böylece
Cuzdan.iss ile cuzdan.py arasında sürüm kayması olamaz.
"""

import os
import re
import subprocess
import sys

# Çıktı bir boruya/dosyaya yönlendirildiğinde Windows cp1252'ye düşüyor ve
# Türkçe karakterli mesajlar UnicodeEncodeError ile betiği çökertiyordu.
# UTF-8'e sabitle; olmadı harf düşür ama asla çökme.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

KOK = os.path.dirname(os.path.abspath(__file__))
SURUM_BILGI_DOSYASI = os.path.join(KOK, "version_info.txt")

# ISCC.exe her makinede Program Files altında olmuyor (kullanıcı kapsamlı
# kurulumda %LOCALAPPDATA% altına iniyor) — bilinen yerlere sırayla bak.
ISCC_ADAYLARI = [
    r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    r"C:\Program Files\Inno Setup 6\ISCC.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Programs\Inno Setup 6\ISCC.exe"),
]


def surumu_oku():
    """cuzdan.py'deki SURUM sabitini okur (modülü içe aktarmadan)."""
    with open(os.path.join(KOK, "cuzdan.py"), encoding="utf-8") as f:
        eslesme = re.search(r'^SURUM\s*=\s*"([^"]+)"', f.read(), re.MULTILINE)
    if not eslesme:
        yaz("cuzdan.py içinde SURUM sabiti bulunamadı.", hata=True)
        sys.exit(1)
    return eslesme.group(1)


def yaz(mesaj, hata=False):
    print(("HATA: " if hata else ">>> ") + mesaj, flush=True)


def calistir(komut, aciklama):
    yaz(aciklama)
    sonuc = subprocess.run(komut, cwd=KOK)
    if sonuc.returncode != 0:
        yaz(f"{aciklama} başarısız (çıkış kodu {sonuc.returncode}).", hata=True)
        sys.exit(sonuc.returncode)


def surum_bilgisi_yaz(surum):
    """Windows'un dosya özelliklerinde göstereceği sürüm bilgisini üretir.
    (Eskiden exe'de hiç sürüm bilgisi yoktu.)"""
    parcalar = [int(p) for p in surum.split(".")]
    while len(parcalar) < 4:
        parcalar.append(0)
    dortlu = ", ".join(str(p) for p in parcalar[:4])
    icerik = f"""# PyInstaller tarafından okunan sürüm bilgisi — yap.py üretir, elle düzenlemeyin.
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({dortlu}), prodvers=({dortlu}),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
    date=(0, 0)),
  kids=[
    StringFileInfo([
      StringTable('041F04B0', [
        StringStruct('CompanyName', 'Cüzdan'),
        StringStruct('FileDescription', 'Cüzdan — Gelir Gider Takibi'),
        StringStruct('FileVersion', '{surum}'),
        StringStruct('InternalName', 'Cuzdan'),
        StringStruct('OriginalFilename', 'Cuzdan.exe'),
        StringStruct('ProductName', 'Cüzdan'),
        StringStruct('ProductVersion', '{surum}')])]),
    VarFileInfo([VarStruct('Translation', [1055, 1200])])
  ]
)
"""
    with open(SURUM_BILGI_DOSYASI, "w", encoding="utf-8") as f:
        f.write(icerik)


def iscc_bul():
    for yol in ISCC_ADAYLARI:
        if yol and os.path.exists(yol):
            return yol
    return None


def main():
    secenekler = set(sys.argv[1:])
    surum = surumu_oku()
    yaz(f"Cüzdan {surum} derleniyor")

    if "--testsiz" not in secenekler:
        calistir([sys.executable, "-m", "unittest", "-q"], "Testler çalıştırılıyor")
    else:
        yaz("UYARI: testler atlandı (--testsiz)")

    surum_bilgisi_yaz(surum)
    calistir([sys.executable, "-m", "PyInstaller", "--noconfirm", "Cuzdan.spec"],
             "exe derleniyor (PyInstaller)")
    exe = os.path.join(KOK, "dist", "Cuzdan.exe")
    yaz(f"exe hazır: {exe}  ({os.path.getsize(exe) / 1048576:.1f} MB)")

    if "--sadece-exe" in secenekler:
        return

    iscc = iscc_bul()
    if not iscc:
        yaz("ISCC.exe bulunamadı; kurulum dosyası üretilmedi. "
            "Inno Setup 6 kurun ya da --sadece-exe kullanın.", hata=True)
        sys.exit(1)

    # Kurulum, PyInstaller'ın ürettiği taze exe'yi kullanmalı
    calistir([iscc, f"/DAppSurum={surum}", "/DExeKaynak=dist\\Cuzdan.exe", "Cuzdan.iss"],
             "Kurulum dosyası üretiliyor (Inno Setup)")
    yaz(f"kurulum hazır: dist_setup\\CuzdanSetup-{surum}.exe")


if __name__ == "__main__":
    main()
