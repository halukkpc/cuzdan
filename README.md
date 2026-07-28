# Cüzdan

Windows için basit, tek dosyalık gelir/gider takip programı. Python + tkinter
ile yazılmıştır, verisini SQLite'ta tutar ve kurulum gerektirmeden çalışan tek
bir `.exe` olarak dağıtılır.

<!-- commit testi: bu satır zararsızdır, silinebilir -->

Kayıt girişi Excel'e benzer: ok tuşlarıyla gezinir, hücreye yazmaya başlayınca
düzenleme açılır, Enter alt satıra geçer, Ctrl+Z son 500 adımı geri alır,
Ctrl+Y geri alınanı yineler, Ctrl+A tüm kayıtları seçer, satır numarasına
Shift+tıklama bir aralığı seçer (toplu silme/kopyalama için), Excel'den
kopyalanmış blok tek seferde yapıştırılır.

## Özellikler

- Yıl/ay sekmeleriyle gezinme, "Tüm Yıl" görünümü
- Tür, kategori ve serbest metin araması (arama tüm kayıtlarda çalışır, 250 ms debounce, Ctrl+F ile odaklanır)
- Özelleştirilebilir gelir/gider kategorileri (ekle, sil, yeniden adlandır — kayıtlar da taşınır)
- Aylık gelir/gider grafiği (trend ve kategori kırılımı arasında geçişli) ve devirli yıllık özet tablosu
- Sorgu sekmesi: tarih aralığı (takvimle), tür, çoklu kategori, tutar aralığı ve metin filtresi; kayıtlı sorgular
- Excel'e (.xlsx) aktarma — hem Kayıtlar hem Sorgu sekmesinden
- Koyu / açık tema
- Günde bir kez otomatik yedek (son 7 yedek saklanır), yedekten geri yükleme, yedeği dışa aktarma
- Açılışta veritabanı bozuk bulunursa Kurtarma Modu: bozuk dosya silinmeden karantinaya alınır, bir yedekten geri yüklenebilir
- Türkçe klavye kod sayfası bozulmalarını (þ→ş, ð→ğ, ý→ı) otomatik onarma
- Aynı anda tek örnek çalışır (ikinci açılış var olan pencereyi öne getirir)

## Kurulum

Standart Windows kurulumu: program `C:\Program Files\Cuzdan\Cuzdan.exe`
altına kurulur (yönetici hakkı/UAC gerekir), tüm kullanıcılar için masaüstü
kısayolu bırakır, Program Ekle/Kaldır'da görünür.

## Veriler nerede duruyor?

    %APPDATA%\Cuzdan\cuzdan.db            veritabanı
    %APPDATA%\Cuzdan\yedekler\            otomatik yedekler

Uygulama verisi her zaman geçerli kullanıcının `%APPDATA%` klasöründedir ve
programı **kaldırmak verileri silmez**.

## Tutar biçimi

Nokta binlik, virgül kuruş ayırıcıdır — Türkçe yazım:

| Yazılan     | Anlamı      |
|-------------|-------------|
| `1.500`     | 1.500,00 ₺  |
| `1.500,50`  | 1.500,50 ₺  |
| `1500`      | 1.500,00 ₺  |
| `1,5`       | 1,50 ₺      |
| `1.5`       | geçersiz — belirsiz olduğu için reddedilir |

Geçersiz ya da eksik bir satır **silinmez**: satır numarası kırmızı `!` olur,
gerekçe ızgaranın altındaki durum çubuğunda yazar ve veritabanındaki son
geçerli hâl korunur. Kaydı silmek için satır numarasına tıklayıp `Delete`'e
basın (ya da sağ tık → Kaydı Sil).

## Geliştirme

Gereksinimler: Python 3.10+ (tkinter ile birlikte), `pip install -r requirements.txt`.

    python cuzdan.py            # çalıştır
    python -m unittest -v       # testler

`test_cuzdan.py` saf işlevleri (tutar ayrıştırma, para biçimi, Türkçe
küçültme) sınar; `test_arayuz.py` gizli bir Tk penceresi ve geçici bir
veritabanıyla uçtan uca senaryoları sınar (ekranı olmayan ortamda atlanır).
Her push/PR'da `.github/workflows/test.yml` testleri Windows runner'ında
coverage ile çalıştırır.

## Derleme

    python yap.py               # testler + exe + kurulum dosyası
    python yap.py --sadece-exe  # yalnızca dist\Cuzdan.exe

Çıktılar `dist\Cuzdan.exe` ve `dist_setup\CuzdanSetup-<sürüm>.exe`.
Kurulum dosyası için [Inno Setup 6](https://jrsoftware.org/isdl.php) gerekir.

Sürümün **tek kaynağı** `cuzdan.py` içindeki `SURUM` sabitidir; `yap.py` bunu
hem exe'nin dosya bilgisine hem de kurulum dosyasına geçirir. Sürüm
yükseltirken yalnızca o satır değiştirilir.

> `Cuzdan.iss` içindeki `AppId` **asla değiştirilmemelidir** — değişirse
> yükseltme yerine ikinci bir kopya kurulur.

### Bilinen eksik: kod imzalama

`.exe` imzasız olduğu için Windows SmartScreen ilk kurulumda uyarı gösterir.
Gidermek için bir kod imzalama sertifikası (OV/EV) gerekir; alındığında
`yap.py` içindeki PyInstaller adımından sonra `signtool sign` çağrısı eklenir.
