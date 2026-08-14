# -*- coding: utf-8 -*-
"""Cüzdan — Basit Gelir/Gider Takip Programı"""

# Tek sürüm kaynağı: Cuzdan.iss bu satırı okuyup kurulum sürümünü buradan alır.
SURUM = "1.4.2"

import os
import sys
import re
import csv
import io
import math
import glob
import bisect
import calendar
import shutil
import sqlite3
import queue
import threading
import contextlib
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox, filedialog, simpledialog
from datetime import date, datetime

# ---------------------------------------------------------------- Temalar
# Modern, minimalist pastel/flat palet — eski parlak/canlı mavi-pembe tonları
# yumuşatılmış, gri tonları daha nötr hale getirilmiştir.
TEMALAR = {
    "koyu": dict(BG="#1e1e2a", PANEL="#1a1a24", SURFACE="#292937", SURF2="#3c3c4c",
                 FG="#cfd3ea", MUTED="#9497ab", GREEN="#9ed6ae", RED="#e3a0b5",
                 BLUE="#8fa8ec", YELLOW="#e8d9a8", BTN_FG="#15151d", ZEBRA="#222230",
                 SECIM="#333a5c"),
    "acik": dict(BG="#fafafa", PANEL="#f1f2f5", SURFACE="#ffffff", SURF2="#e3e5ea",
                 FG="#33363d", MUTED="#767b87", GREEN="#3fa373", RED="#d97a93",
                 BLUE="#5b7fd9", YELLOW="#d3a44e", BTN_FG="#ffffff", ZEBRA="#f5f6f8",
                 SECIM="#dbe5fa"),
}


def tema_uygula(ad):
    """Seçilen temanın renklerini modül genelindeki adlara yükler."""
    globals().update(TEMALAR["acik" if ad == "acik" else "koyu"])


tema_uygula("koyu")

FONT      = ("Segoe UI", 10)
FONT_B    = ("Segoe UI", 10, "bold")
FONT_BIG  = ("Segoe UI", 16, "bold")
FONT_HEAD = ("Segoe UI", 12, "bold")

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
         "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

GELIR_KAT = ["Maaş", "Ek Gelir", "Prim", "İkramiye", "Serbest Meslek",
             "Yatırım", "Faiz", "Temettü", "Kira Geliri", "Emekli Maaşı",
             "Burs", "Hediye", "İade", "Satış", "Diğer"]
GIDER_KAT = ["Market", "Kira", "Fatura", "Ulaşım", "Sağlık",
             "Eğlence", "Giyim", "Eğitim", "Diğer"]

# Varsayılan kategori listesi her güncellendiğinde bu sayı artırılır; mevcut
# kullanıcıların veritabanına yeni varsayılanlar bir kez eklenir.
VARSAYILAN_KAT_SURUM = 2

# Bozuk Türkçe metin onarımı tek seferlik bir göçtür; onarım kuralları
# değiştiğinde bu sayı artırılır ve göç bir kez daha çalıştırılır.
METIN_ONARIM_SURUM = 1

# Ctrl+Z geçmişinin taşıyacağı en fazla adım sayısı. Her adım tek bir işlem
# grubudur (hücre düzenleme, satır silme, çoklu yapıştırma bir grup olabilir).
GERI_AL_SINIRI = 500

# Türkçe klavye (cp1254) baytlarının Windows sistem kod sayfası (cp1252) ile
# yanlış yorumlanması sonucu bozulan karakterler: þ→ş ð→ğ ý→ı (ve büyükleri)
TR_BOZUK_TABLO = str.maketrans("þÞðÐýÝ", "şŞğĞıİ")

# Excel benzeri ızgara sütunları: (alan, başlık, minsize, weight)
# Dördüncü öğe (weight) sütunun grid_columnconfigure ağırlığıdır: pencere
# daraltılıp genişletilince ekstra alan HER sütuna EŞİT (homojen) dağılsın
# diye hepsi 1 — önceden yalnızca Açıklama'nın ağırlığı vardı, bu yüzden
# pencere boyutu değişince sadece o sütun tepki veriyordu.
IZGARA_KOLONLAR = [
    ("tarih",    "Tarih",     95, 1),
    ("tur",      "Tür",       80, 1),
    ("kategori", "Kategori", 120, 1),
    ("aciklama", "Açıklama", 200, 1),
    ("tutar",    "Tutar",    110, 1),
]

# Açılır liste (Combobox) olan hücrelerde metnin sağına konan görsel ok. Bu
# sütunların hücreleri "Gider   ▾" gibi gösterilir; okuma/yapıştırma sırasında
# _hucre_metni_al ile temizlenir. İki normal boşluk + ok = kopyala/yapıştırda
# kolayca ayrıştırılır.
ACILIR_LISTE_ALANLARI = {"tur", "kategori"}
ACILIR_OK = "  ▾"


def veri_klasoru():
    base = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Cuzdan")
    os.makedirs(base, exist_ok=True)
    return base


def veri_yolu():
    return os.path.join(veri_klasoru(), "cuzdan.db")


def yedek_klasoru():
    klasor = os.path.join(veri_klasoru(), "yedekler")
    os.makedirs(klasor, exist_ok=True)
    return klasor


def kaynak(dosya):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, dosya)


def tr_kucuk(s):
    """Türkçe kurallarına göre küçültür (I→ı, İ→i). SQLite'ın LIKE'ı yalnızca
    ASCII harfleri katladığı için arama bu işlevle iki tarafa da uygulanır."""
    if s is None:
        return None
    return s.replace("I", "ı").replace("İ", "i").lower()


def like_kalip(metin):
    """Arama metnini LIKE kalıbına çevirir. Kullanıcının yazdığı % _ \\
    karakterleri joker değil düz metin sayılır; sorgu ESCAPE '\\' ile
    çalıştırılmalıdır. (Yoksa "%50" araması tüm kayıtları buluyordu.)"""
    m = metin.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{m}%"


# Görünmez ASCII kontrol karakterleri (NUL, BEL, vb.). Tab/satır sonu kasıtlı
# olarak burada YOK — onlar çoklu hücre yapıştırma ayrıştırmasının konusu.
_KONTROL_KARAKTERI = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def kontrol_karakterlerini_temizle(s):
    """NUL ve diğer görünmez ASCII kontrol karakterlerini siler. Panodan
    açıklama gibi serbest metin alanlarına sessizce karışabiliyorlardı."""
    if not s:
        return s
    return _KONTROL_KARAKTERI.sub("", s)


# CSV/XLSX formül enjeksiyonunu tetikleyen öncü karakterler (OWASP CSV
# Injection): bunlardan biriyle başlayan bir hücre, Excel'de açıldığında
# formül olarak yorumlanabilir.
_FORMUL_TETIKLEYICI = ("=", "+", "-", "@")


def excel_enjeksiyonundan_temizle(s):
    """Excel'e aktarılacak serbest metni formül enjeksiyonuna karşı zararsız
    hale getirir: '=', '+', '-', '@' ile başlıyorsa önüne tek tırnak (')
    koyar. openpyxl, "=" ile başlayan bir string'i KENDİLİĞİNDEN formül
    hücresine (data_type='f') çeviriyordu — dosya Excel'de açılınca bu
    içerik çalıştırılabiliyordu. Tek tırnak, hücreyi açıkça düz metin
    (data_type='s') yapıyor — doğruladım, openpyxl bunu formüle çevirmiyor."""
    if s and s[:1] in _FORMUL_TETIKLEYICI:
        return "'" + s
    return s


def para(n):
    s = f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s + " ₺"


# float'ın ardışık her tam sayıyı kesin temsil edebildiği üst sınır (2**53).
# Bunun ötesindeki "doğru" gruplanmış bir tutar bile sessizce farklı bir tam
# sayıya yuvarlanabilir (örn. 9.007.199.254.740.993 -> ...992.0) — bu yüzden
# tutar_coz sınırın üstünü kabul etmez.
TUTAR_UST_SINIR = 2 ** 53

# Makul kayıt tarihi aralığı: bir gelir/gider takip uygulamasında 1950
# öncesi ya da bugünden onlarca yıl sonrası bir tarih neredeyse kesinlikle
# yanlışlıkla girilmiş bir yazım hatasıdır (örn. "1900" ya da "2100" yılı) —
# gerçek bir kayıt değil. Üst sınır "bugün + tolerans" şeklinde göreli tutulur
# ki yıllar geçtikçe elle güncellenmesi gerekmesin.
TARIH_YIL_ALT_SINIR = 1950
TARIH_YIL_UST_TOLERANS = 10


def tutar_coz(metin):
    """Türkçe biçimli tutar metnini sayıya çevirir; çözülemezse None döner.

    Nokta HER ZAMAN binlik ayırıcıdır ("1.500" → 1500), virgül ondalık
    ayırıcıdır ("1.500,50" → 1500.5). Önceki sürüm virgül yoksa noktayı
    ondalık sayıyordu ve "1.500" sessizce 1,50 ₺ olarak kaydediliyordu.

    Belirsiz gruplama (örn. "1.5") kabul EDİLMEZ: yanlış tutarı sessizce
    kaydetmektense satırı kaydedilmemiş bırakıp kullanıcıyı uyarmak yeğdir.
    """
    if metin is None:
        return None
    m = metin.replace("₺", "").replace(" ", "").replace(" ", "").strip()
    if m[:1] in ("+", "−", "-"):
        # İşaret yalnızca BAŞTA anlamlıdır; içerideki işaret ("1-5" gibi)
        # aşağıdaki rakam denetimine takılıp metni geçersiz kılar. Eskiden
        # işaretler her yerden siliniyordu ve "1-5" sessizce 15 oluyordu.
        #
        # tutar_coz yalnızca BÜYÜKLÜK ayrıştırır — işaretin satırın Tür'üyle
        # TUTARLI olup olmadığı burada değil, satır seviyesinde denetlenir
        # (bkz. _yapistir_hucre_degeri): "-500" tek başına yeterli bilgi
        # değildir, aynı satırın Tür'ü de gerekir. Örn. dışa aktarılmış bir
        # Gider'in "-500,00" gösterimi, satırın Tür'ü Gider ise tutarlıdır
        # ve büyüklüğü burada çözülür.
        m = m[1:]
    if not m or m.count(",") > 1:
        return None
    tam, _, kesir = m.partition(",")
    if kesir and not kesir.isdigit():
        return None
    parcalar = (tam or "0").split(".")
    if not all(p.isdigit() for p in parcalar):
        return None
    # Binlik gruplama: ilk grup 1-3 hane, sonraki gruplar tam 3 hane
    if len(parcalar) > 1 and (len(parcalar[0]) > 3
                              or any(len(p) != 3 for p in parcalar[1:])):
        return None
    # Float'a çevirmeden ÖNCE tam sayı kısmını kesin (arbitrary-precision)
    # int ile sınıra karşı denetle: örn. 9.007.199.254.740.993 float()'a
    # gittiğinde zaten 9007199254740992.0'a yuvarlanıyor, yani dönüşümden
    # SONRA ">" ile karşılaştırmak sınırı aşan değeri sınırın KENDİSİYMİŞ
    # gibi gösterip kaçırıyordu.
    if int("".join(parcalar)) > TUTAR_UST_SINIR:
        return None
    try:
        sonuc = float(f"{''.join(parcalar)}.{kesir or 0}")
    except ValueError:
        return None
    if not math.isfinite(sonuc):
        return None
    return sonuc


def _yuvarlak_nokta(x1, y1, x2, y2, r):
    """Yuvarlak köşeli dikdörtgen için create_polygon(..., smooth=True)
    noktaları — Tkinter canvas'ta köşeleri yuvarlatmanın standart yöntemi."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    return [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]


class YuvarlakButon(tk.Canvas):
    """Apple tarzı yuvarlak köşeli tıklanabilir düğme. tk.Button'un bg/fg/
    activebackground/activeforeground/text/command özelliklerini .config()
    üzerinden aynı isimlerle destekler, böylece mevcut çağıran kodda
    (örn. _dugme_boya) değişiklik gerekmez."""

    def __init__(self, parent, text="", command=None, bg="#000000", fg="#ffffff",
                 activebackground=None, activeforeground=None, font=None,
                 radius=8, padx=14, pady=7, cursor="hand2", border=None):
        super().__init__(parent, highlightthickness=0, bd=0, bg=parent.cget("bg"))
        self._komut = command
        self._radius = radius
        self._metin = text
        self._font = font or FONT_B
        self._padx, self._pady = padx, pady
        self._border = border
        self._renk = dict(bg=bg, fg=fg, aktif_bg=activebackground or bg,
                          aktif_fg=activeforeground or fg)
        self._hover = False
        self.configure(cursor=cursor)
        self.bind("<Configure>", lambda e: self._ciz())
        self.bind("<Enter>", lambda e: self._hover_ayarla(True))
        self.bind("<Leave>", lambda e: self._hover_ayarla(False))
        self.bind("<Button-1>", lambda e: self._tikla())
        self._olcu_ayarla()

    def _olcu_ayarla(self):
        fnt = tkfont.Font(font=self._font)
        w = fnt.measure(self._metin) + 2 * self._padx
        h = fnt.metrics("linespace") + 2 * self._pady
        self.configure(width=w, height=h)

    def _ciz(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        renk = self._renk["aktif_bg"] if self._hover else self._renk["bg"]
        fg = self._renk["aktif_fg"] if self._hover else self._renk["fg"]
        noktalar = _yuvarlak_nokta(1, 1, w - 1, h - 1, self._radius)
        self.create_polygon(noktalar, smooth=True, fill=renk,
                            outline=self._border or renk, width=1)
        self.create_text(w / 2, h / 2, text=self._metin, fill=fg, font=self._font)

    def _hover_ayarla(self, durum):
        self._hover = durum
        self._ciz()

    def _tikla(self):
        if self._komut:
            self._komut()

    def config(self, **kw):
        eslesme = {"bg": "bg", "fg": "fg", "activebackground": "aktif_bg",
                  "activeforeground": "aktif_fg"}
        yeniden_olculendir = False
        for anahtar in list(kw):
            if anahtar in eslesme:
                self._renk[eslesme[anahtar]] = kw.pop(anahtar)
            elif anahtar == "text":
                self._metin = kw.pop(anahtar)
                yeniden_olculendir = True
            elif anahtar == "command":
                self._komut = kw.pop(anahtar)
            elif anahtar == "state":
                kw.pop(anahtar)  # disabled durumu şimdilik desteklenmiyor
        if kw:
            super().config(**kw)
        if yeniden_olculendir:
            self._olcu_ayarla()
        self._ciz()
    configure = config

    def cget(self, key):
        eslesme = {"bg": "bg", "fg": "fg", "activebackground": "aktif_bg",
                  "activeforeground": "aktif_fg"}
        if key in eslesme:
            return self._renk[eslesme[key]]
        if key == "text":
            return self._metin
        return super().cget(key)

    def __getitem__(self, key):
        return self.cget(key)


class YuvarlakPanel(tk.Canvas):
    """Yuvarlak köşeli zemin paneli. `.ic` özniteliği panelle aynı renkteki
    iç çerçevedir — asıl içerik oraya eklenir. `.ic`, panel köşelerinin
    her zaman görünür kalması için kenarlardan `radius` kadar içeri
    yerleştirilir (Canvas'a gömülü pencereler her zaman çizilen şekillerin
    ÜSTÜNDE göründüğünden, köşeleri örtmemesi için bu içe boşluk şart)."""

    def __init__(self, parent, bg, radius=10):
        super().__init__(parent, highlightthickness=0, bd=0, bg=parent.cget("bg"))
        self._panel_bg = bg
        self._radius = radius
        self.ic = tk.Frame(self, bg=bg)
        self._ic_win = self.create_window(0, 0, window=self.ic, anchor="nw")
        self.bind("<Configure>", self._yeniden_ciz)

    def _yeniden_ciz(self, event=None):
        self.delete("zemin")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        noktalar = _yuvarlak_nokta(0, 0, w, h, self._radius)
        self.create_polygon(noktalar, smooth=True, fill=self._panel_bg,
                            outline="", tags="zemin")
        self.tag_lower("zemin")
        m = self._radius
        self.coords(self._ic_win, m, m)
        self.itemconfigure(self._ic_win, width=max(1, w - 2 * m),
                           height=max(1, h - 2 * m))


class TakvimPopup(tk.Toplevel):
    """Basit takvim seçici. Bir tk.Entry'nin altında GG.AA.YYYY biçiminde
    tarih üretir. Dışarıya tıklanınca ya da Escape'e basılınca kapanır.
    Bağımsız bir sınıf — tkcalendar gibi ek paket gerektirmesin diye
    Tk'nin kendi widget'larıyla yazıldı."""

    HAFTA_ADLARI = ["Pt", "Sa", "Ça", "Pe", "Cu", "Ct", "Pz"]

    # Uygulama genelinde tek popup açık olsun: yeni bir takvim açılırken
    # önce eskisini kapatır (kullanıcı 📅'e üst üste tıklarsa da tek pencere
    # kalır; başlangıç kutusundan bitiş kutusuna geçince de eski kapanır).
    _aktif = None

    def __init__(self, entry):
        if TakvimPopup._aktif is not None and TakvimPopup._aktif.winfo_exists():
            TakvimPopup._aktif.destroy()
        TakvimPopup._aktif = self
        super().__init__(entry.winfo_toplevel())
        # withdraw + konumlandır + deiconify: Tk'de popup'ı doğru yerde
        # göstermenin standart yolu. Aksi halde Windows pencereyi kendi
        # seçtiği varsayılan konumda (ekranın sol üstünde) çiziyor.
        self.withdraw()
        self.entry = entry
        self.title("Tarih Seç")
        self.resizable(False, False)
        self.transient(entry.winfo_toplevel())
        self.configure(bg=SURFACE)

        # Başlangıç: entry doluysa onu yorumla, yoksa bugün
        try:
            baslangic = datetime.strptime(entry.get().strip(), "%d.%m.%Y").date()
        except ValueError:
            baslangic = date.today()
        self._yil, self._ay = baslangic.year, baslangic.month
        self._secili = baslangic

        # Üst gezinti çubuğu (◀ Ay Yıl ▶). Kapatma için pencere başlığındaki
        # X yeterli; ayrıca Escape de kapatır.
        ust = tk.Frame(self, bg=SURFACE)
        ust.pack(fill="x", padx=6, pady=(6, 2))
        sol = tk.Label(ust, text="◀", bg=SURFACE, fg=FG, font=FONT_B, padx=8,
                       cursor="hand2")
        sol.pack(side="left")
        sol.bind("<Button-1>", lambda e: self._ay_kaydir(-1))
        self._ust_etiket = tk.Label(ust, text="", bg=SURFACE, fg=FG,
                                    font=FONT_B, width=14)
        self._ust_etiket.pack(side="left", expand=True)
        sag = tk.Label(ust, text="▶", bg=SURFACE, fg=FG, font=FONT_B, padx=8,
                       cursor="hand2")
        sag.pack(side="right")
        sag.bind("<Button-1>", lambda e: self._ay_kaydir(1))

        # Alt: Bugün kısayolu + Temizle
        self._grid = tk.Frame(self, bg=SURFACE)
        self._grid.pack(padx=6, pady=(0, 4))
        alt = tk.Frame(self, bg=SURFACE)
        alt.pack(fill="x", padx=6, pady=(0, 6))
        bugun_lbl = tk.Label(alt, text="Bugün", bg=SURF2, fg=FG,
                             font=("Segoe UI", 8), padx=8, pady=2, cursor="hand2")
        bugun_lbl.pack(side="left")
        bugun_lbl.bind("<Button-1>", lambda e: self._gun_sec(date.today()))
        temizle_lbl = tk.Label(alt, text="Temizle", bg=SURF2, fg=FG,
                               font=("Segoe UI", 8), padx=8, pady=2, cursor="hand2")
        temizle_lbl.pack(side="right")
        temizle_lbl.bind("<Button-1>", lambda e: self._temizle())

        self._ciz()
        self.update_idletasks()  # boyutlar hesaplansın ki konum doğru olsun
        self._konumla()
        self.deiconify()          # şimdi göster — konumu belirlendikten sonra
        self.bind("<Escape>", lambda e: self.destroy())
        self.lift()
        # Klavye odağını popup'a al: hem Escape odak ana penceredeyken de
        # çalışır, hem de dışarıya tıklanınca (odak kaybı) popup kendini
        # kapatır — docstring'deki "dışarıya tıklanınca kapanır" sözü bu.
        self.focus_set()
        self.bind("<FocusOut>", self._odak_kaybi)
        self._topmost_isi = None
        try:
            # Kısa süreli topmost: ana pencere önde olsa bile üstte açılsın,
            # sonra normal davranışa dönsün (başka pencerelere geçince arkaya alınsın)
            self.attributes("-topmost", True)
            # Bekleyen after işi id'si saklanır ki pencere 200ms dolmadan
            # kapatılırsa destroy() onu iptal edebilsin. Eskiden yalnızca
            # callback içinde winfo_exists() ile korunuyordu, ama widget yok
            # edildikten sonra winfo_exists() çağrısının KENDİSİ de "invalid
            # command name" TclError'ı fırlatıyordu (Tcl komutu zaten silinmiş).
            self._topmost_isi = self.after(200, self._topmost_kapat)
        except tk.TclError:
            pass

    def _topmost_kapat(self):
        self._topmost_isi = None
        try:
            self.attributes("-topmost", False)
        except tk.TclError:
            pass

    def _konumla(self):
        e = self.entry
        e.update_idletasks()
        x = e.winfo_rootx()
        y = e.winfo_rooty() + e.winfo_height() + 2
        # Ekran altına taşarsa üstüne al
        self.update_idletasks()
        ekran_h = self.winfo_screenheight()
        if y + self.winfo_reqheight() > ekran_h - 20:
            y = e.winfo_rooty() - self.winfo_reqheight() - 2
        self.geometry(f"+{x}+{y}")

    def _ay_kaydir(self, delta):
        toplam = self._yil * 12 + (self._ay - 1) + delta
        self._yil, ay0 = divmod(toplam, 12)
        self._ay = ay0 + 1
        self._ciz()

    def _ciz(self):
        for w in self._grid.winfo_children():
            w.destroy()
        self._ust_etiket.config(text=f"{AYLAR[self._ay - 1]} {self._yil}")
        for i, ad in enumerate(self.HAFTA_ADLARI):
            tk.Label(self._grid, text=ad, bg=SURFACE, fg=MUTED,
                     font=("Segoe UI", 8, "bold"), width=3
                     ).grid(row=0, column=i, padx=1, pady=1)
        bugun = date.today()
        for hafta_i, hafta in enumerate(
                calendar.monthcalendar(self._yil, self._ay), start=1):
            for sut_i, gun in enumerate(hafta):
                if gun == 0:
                    continue
                d = date(self._yil, self._ay, gun)
                secili = (d == self._secili)
                bugun_mu = (d == bugun)
                bg = BLUE if secili else (SURF2 if bugun_mu else SURFACE)
                fg = BTN_FG if secili else FG
                b = tk.Label(self._grid, text=str(gun), bg=bg, fg=fg,
                             font=("Segoe UI", 9), width=3, padx=2, pady=2,
                             cursor="hand2")
                b.grid(row=hafta_i, column=sut_i, padx=1, pady=1)
                b.bind("<Button-1>", lambda e, dd=d: self._gun_sec(dd))
                if not secili:
                    b.bind("<Enter>", lambda e, w=b, bmu=bugun_mu:
                           w.config(bg=SURF2 if not bmu else BLUE, fg=FG))
                    b.bind("<Leave>", lambda e, w=b, bmu=bugun_mu:
                           w.config(bg=SURF2 if bmu else SURFACE, fg=FG))

    def _gun_sec(self, d):
        self.entry.config(state="normal")   # devre dışıysa geçici olarak aç
        self.entry.delete(0, "end")
        self.entry.insert(0, d.strftime("%d.%m.%Y"))
        # Kullanıcı Enter'a basmış gibi olay üret — bu bağlanan Return ateşlesin
        self.entry.event_generate("<Return>")
        self.destroy()

    def _temizle(self):
        self.entry.config(state="normal")
        self.entry.delete(0, "end")
        self.entry.event_generate("<Return>")
        self.destroy()

    def _odak_kaybi(self, event=None):
        """Odak popup dışına çıktı (dışarıya ya da başka pencereye tıklandı):
        kapan. Gün etiketleri (Label) tıklamayla odak almadığından popup içi
        tıklamalar bu olayı üretmez; olay yalnızca gerçek dışarı geçişte gelir."""
        if not self.winfo_exists():
            return
        try:
            odak = self.focus_get()
        except (KeyError, tk.TclError):
            odak = None  # odak Tk'nin tanımadığı bir yerde (örn. menü/başka uygulama)
        if odak is not None and (odak is self
                                 or str(odak).startswith(str(self) + ".")):
            return  # odak hâlâ popup'ın içinde — kapanma
        self.destroy()

    def destroy(self):
        if TakvimPopup._aktif is self:
            TakvimPopup._aktif = None
        if self._topmost_isi is not None:
            try:
                self.after_cancel(self._topmost_isi)
            except Exception:
                pass
            self._topmost_isi = None
        super().destroy()



# Pencere başlığı tek yerde tanımlı: hem __init__ hem tek-örnek denetimi
# (var olan pencereyi başlığından bulur) aynı metni kullansın.
PENCERE_BASLIGI = f"Cüzdan {SURUM} — Gelir Gider Takibi"


class Cuzdan(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(PENCERE_BASLIGI)
        self.geometry("1265x700")  # varsayılan genişlik %10 artırıldı (1150 -> 1265)
        # Alt sınır ay çubuğuna göre: 270 (sol panel) + 32 (boşluk) + ~868
        # (12 ay + "Tüm Yıl"). Daha dar pencerede son ay düğmeleri kırpılıp
        # tıklanamaz hale geliyordu.
        self.minsize(1190, 600)
        try:
            self.iconbitmap(kaynak("cuzdan.ico"))
        except Exception:
            pass

        self.db = self._db_ac()
        self._semayi_kur()
        self._pragma_denetle_logla()
        self._yedek_al()
        self._kolon_genislikleri = self._kolon_genislikleri_yukle()
        self._resize_kolon = None
        self._geri_al_yigini = []    # Ctrl+Z: her öğe bir işlem grubu (liste)
        self._yinele_yigini = []     # Ctrl+Y: geri alınan gruplar buraya taşınır
        self._geri_al_grup = None    # açık grup varsa işlemler buraya toplanır
        self._toplu_yazim = False    # True iken _satiri_kaydet ara-commit yapmaz

        satir = self.db.execute(
            "SELECT deger FROM ayarlar WHERE anahtar='tema'").fetchone()
        self.tema = satir[0] if satir else "koyu"
        tema_uygula(self.tema)
        self.configure(bg=BG)

        # Türkçe karakter düzeltmesi: bu etikete sahip tüm giriş kutularında
        # tuş basımları önce _tr_tus'tan geçer
        self.bind_class("TRDuzelt", "<KeyPress>", self._tr_tus)
        self.protocol("WM_DELETE_WINDOW", self._kapat)
        # Windows oturum kapatma/yeniden başlatma penceremize WM_DELETE_WINDOW
        # DEĞİL, WM_QUERYENDSESSION gönderir; Tk bunu ayrı bir "WM_SAVE_YOURSELF"
        # protokolüne çevirir (bkz. Tk kaynağı win/tkWinWm.c, WM_QUERYENDSESSION
        # case'i). Bu işleyici olmadan oturum kapanışında _kapat hiç çalışmaz:
        # açık hücre düzenlemesi commit edilmez, kapanış yedeği alınmaz.
        self.protocol("WM_SAVE_YOURSELF", self._kapat)
        self.report_callback_exception = self._callback_hatasi
        self._stil()
        self._arayuz()
        self.yenile()

    def _callback_hatasi(self, exc_type, exc_value, exc_tb):
        """Tk'nin varsayılan davranışı, olay callback'lerindeki (buton
        tıklama, tuş basımı vb.) beklenmeyen istisnaları yalnızca konsola
        yazıp yutmaktır. Windowed PyInstaller derlemesinde konsol olmadığı
        için bu hatalar kullanıcıya hiç görünmeden kayboluyordu ve işlem
        yarım kalmış oluyordu. Burada hem log dosyasına yazıp hem kullanıcıya
        gösteriyoruz."""
        _hata_logla(exc_type, exc_value, exc_tb)
        try:
            messagebox.showerror(
                "Beklenmeyen hata",
                "Bir işlem sırasında beklenmeyen bir hata oluştu.\n"
                f"Ayrıntı %APPDATA%\\Cuzdan\\hata.log dosyasına kaydedildi.\n\n"
                f"Teknik ayrıntı: {_exc_ozet(exc_type, exc_value)}")
        except Exception:
            pass

    def _kapat(self):
        """Pencere kapanırken açık hücre düzenlemesini tamamlar ve veritabanını
        düzgünce kapatır (önceden bekleyen düzenleme kaydedilmeden gidiyordu)."""
        try:
            self._editoru_bitir()
        except Exception:
            pass
        # Bekleyen debounce iptal edilmezse pencere yok olduktan sonra Tk
        # "invalid command" istisnası atıyor
        if getattr(self, "_arama_isi", None):
            try:
                self.after_cancel(self._arama_isi)
            except Exception:
                pass
            self._arama_isi = None
        try:
            self._eksik_satirlari_uyar()
        except Exception:
            pass
        # Kapanışta da yedek al: açılış yedeği yalnızca bir önceki oturumu
        # yansıtıyordu; program gün boyu açık kalıp çökerse ya da veritabanı
        # bozulursa gün içindeki değişiklikler yedeksiz kalıyordu.
        try:
            self.db.commit()
            self._yedek_al()
        except Exception:
            pass
        try:
            self.db.close()
        except Exception:
            pass
        self.destroy()

    # ------------------------------------------------------------ Veritabanı
    @staticmethod
    def _db_ac():
        """Veritabanını açar ve SQL'den çağrılabilen Türkçe küçültme işlevini
        kaydeder. Geri yükleme sonrası yeniden bağlanırken de kullanılır."""
        db = sqlite3.connect(veri_yolu())
        db.create_function("trkucuk", 1, tr_kucuk)
        return db

    def _semayi_kur(self):
        self.db.execute("""CREATE TABLE IF NOT EXISTS kayitlar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tarih TEXT NOT NULL,
            tur TEXT NOT NULL,
            kategori TEXT NOT NULL,
            aciklama TEXT DEFAULT '',
            tutar REAL NOT NULL)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS ayarlar (
            anahtar TEXT PRIMARY KEY,
            deger TEXT)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS kategoriler (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tur TEXT NOT NULL,
            ad TEXT NOT NULL,
            UNIQUE(tur, ad))""")

        surum_r = self.db.execute(
            "SELECT deger FROM ayarlar WHERE anahtar='kategori_surum'").fetchone()
        surum = int(surum_r[0]) if surum_r else 0
        bos = self.db.execute("SELECT COUNT(*) FROM kategoriler").fetchone()[0] == 0
        # İlk kurulumda tüm varsayılanları, sonraki güncellemelerde yalnızca yeni
        # eklenen varsayılanları (INSERT OR IGNORE) yükle. Kullanıcının sildiği
        # kategoriler geri gelmez çünkü sürüm bir kez yükseltilir.
        if bos or surum < VARSAYILAN_KAT_SURUM:
            for ad in GELIR_KAT:
                self.db.execute("INSERT OR IGNORE INTO kategoriler (tur, ad) "
                                "VALUES ('Gelir', ?)", (ad,))
            for ad in GIDER_KAT:
                self.db.execute("INSERT OR IGNORE INTO kategoriler (tur, ad) "
                                "VALUES ('Gider', ?)", (ad,))
            self.db.execute("INSERT OR REPLACE INTO ayarlar (anahtar, deger) "
                            "VALUES ('kategori_surum', ?)", (str(VARSAYILAN_KAT_SURUM),))

        # Metin onarımı tek seferlik bir göçtür: bayrağı veritabanında tutulur,
        # böylece her açılışta tüm kayıtlar taranmaz (büyük veride açılışı
        # yavaşlatıyordu). Yedekten dönülen eski bir dosyada bayrak yoksa
        # onarım orada yeniden çalışır — istenen davranış budur.
        onarim_r = self.db.execute(
            "SELECT deger FROM ayarlar WHERE anahtar='metin_onarim_surum'").fetchone()
        if (int(onarim_r[0]) if onarim_r else 0) < METIN_ONARIM_SURUM:
            self._metinleri_onar()
            self.db.execute("INSERT OR REPLACE INTO ayarlar (anahtar, deger) "
                            "VALUES ('metin_onarim_surum', ?)",
                            (str(METIN_ONARIM_SURUM),))
        self.db.commit()

    def _metinleri_onar(self):
        """Tek seferlik veri göçü: bozuk kod sayfasıyla kaydedilmiş Türkçe
        metinleri düzeltir ve yazım hatalı kategori adlarını birleştirir."""
        for kid, kat, acik in self.db.execute(
                "SELECT id, kategori, aciklama FROM kayitlar").fetchall():
            y_kat, y_acik = self._turkce_duzelt(kat), self._turkce_duzelt(acik or "")
            if (y_kat, y_acik) != (kat, acik or ""):
                self.db.execute("UPDATE kayitlar SET kategori=?, aciklama=? "
                                "WHERE id=?", (y_kat, y_acik, kid))
        for kid, ad in self.db.execute("SELECT id, ad FROM kategoriler").fetchall():
            y_ad = self._turkce_duzelt(ad)
            if y_ad != ad:
                try:
                    self.db.execute("UPDATE kategoriler SET ad=? WHERE id=?",
                                    (y_ad, kid))
                except sqlite3.IntegrityError:
                    self.db.execute("DELETE FROM kategoriler WHERE id=?", (kid,))

        # Yazım hatalı/mükerrer kategori adlarını doğrusuyla birleştir
        # (örn. "Ulasim" -> "Ulaşım"); mevcut kayıtlar da güncel ada taşınır
        for yanlis, dogru in {"Ulasim": "Ulaşım"}.items():
            self.db.execute("UPDATE kayitlar SET kategori=? WHERE kategori=?",
                            (dogru, yanlis))
            for (tur,) in self.db.execute(
                    "SELECT tur FROM kategoriler WHERE ad=?", (yanlis,)).fetchall():
                self.db.execute("INSERT OR IGNORE INTO kategoriler (tur, ad) "
                                "VALUES (?, ?)", (tur, dogru))
            self.db.execute("DELETE FROM kategoriler WHERE ad=?", (yanlis,))

    @staticmethod
    def _turkce_duzelt(s):
        """Kod sayfası uyuşmazlığıyla bozulmuş Türkçe karakterleri düzeltir
        (þ→ş, ð→ğ, ý→ı). Karakter karakter çalışır; doğru metinlere dokunmaz."""
        return s.translate(TR_BOZUK_TABLO)

    def _tr_tus(self, event):
        """Bozuk gelen Türkçe karakteri daha tuşa basılırken düzeltir; böylece
        kullanıcı yazarken de doğru harfi görür."""
        if not event.char:
            return None
        duz = event.char.translate(TR_BOZUK_TABLO)
        if duz == event.char:
            return None  # bozuk karakter değil, normal akışa bırak
        w = event.widget
        try:
            if w.selection_present():
                w.delete("sel.first", "sel.last")
            w.insert("insert", duz)
        except (AttributeError, tk.TclError):
            return None
        return "break"  # varsayılan (bozuk) ekleme yapılmasın

    def _tr_bagla(self, w):
        """Widget'a tuş-düzeltme etiketini en öne ekler."""
        w.bindtags(("TRDuzelt",) + w.bindtags())
        return w

    def _db_yedekle_dosyaya(self, hedef):
        """self.db'nin tutarlı bir kopyasını hedef dosyaya yazar (sqlite
        backup API'si; düz dosya kopyası açık bir yazmanın ortasına denk
        gelip bozuk kopya üretebilir). Hem otomatik açılış yedeği hem de
        kullanıcının elle dışa aktardığı yedek bunu kullanır.

        self.db.backup(), KAYNAK bağlantıda commit edilmemiş bir işlem
        açıkken çağrılırsa SQLite içeride SQLITE_BUSY'yi süresiz yeniden
        deneyip UYGULAMAYI TAMAMEN KİLİTLEYEBİLİYOR (test sırasında canlı
        doğrulandı — teorik değil). Şu anki çağıranlar (açılış, kapanış)
        zaten commit edilmiş durumda çağırıyor, ama bu varsayıma sessizce
        güvenmek yerine burada açıkça garanti ediyoruz."""
        if self.db.in_transaction:
            self.db.commit()
        dest = sqlite3.connect(hedef)
        with dest:
            self.db.backup(dest)
        dest.close()

    def _yedek_al(self):
        """Açılış ve kapanışta çağrılır ama günde EN FAZLA BİR yedek dosyası
        üretir (bugüne ait bir yedek zaten varsa atlar) — aynı gün içinde
        birden çok aç/kapat döngüsü aynı yedeği tekrar tekrar almasın. Son 7
        gün saklanır. Hata varsa uygulama açılışını engellemez ama gerekçesini
        yedekler klasöründeki hata.log'a yazar — böylece disk dolu / izin yok
        gibi sessiz aksaklıklar tespit edilebilir."""
        try:
            klasor = yedek_klasoru()
            bugun_damgasi = date.today().strftime("%Y%m%d")
            bugunku = glob.glob(os.path.join(klasor, f"cuzdan_{bugun_damgasi}_*.db"))
            if not bugunku:
                damga = datetime.now().strftime("%Y%m%d_%H%M%S")
                hedef = os.path.join(klasor, f"cuzdan_{damga}.db")
                self._db_yedekle_dosyaya(hedef)
            yedekler = sorted(glob.glob(os.path.join(klasor, "cuzdan_*.db")))
            for eski in yedekler[:-7]:
                os.remove(eski)
        except Exception as hata:
            try:
                with open(os.path.join(yedek_klasoru(), "hata.log"),
                          "a", encoding="utf-8") as f:
                    f.write(f"{datetime.now().isoformat()} yedek alınamadı: "
                            f"{type(hata).__name__}: {hata}\n")
            except Exception:
                pass  # log da yazılamadıysa yapacak bir şey yok

    def _pragma_denetle_logla(self):
        """Açılışta GERÇEK pragma değerlerini (varsayım değil) sorgulayıp
        hata.log'a yazar; dayanıklılık iddiası ('commit dönmüşse veri
        diskte') bu değerlere dayanır ve bir kütüphane/ortam bunları
        değiştirebileceği için her açılışta yeniden doğrulanır. Beklenenden
        farklıysa ayrıca UYARI satırı düşülür."""
        beklenen = {"journal_mode": "delete", "synchronous": 2, "foreign_keys": 0}
        satirlar = []
        uyarilar = []
        for pragma, beklenen_deger in beklenen.items():
            deger = self.db.execute(f"PRAGMA {pragma}").fetchone()[0]
            satirlar.append(f"{pragma}={deger}")
            if deger != beklenen_deger:
                uyarilar.append(
                    f"{pragma} beklenen {beklenen_deger!r} yerine {deger!r}")
        try:
            with open(os.path.join(veri_klasoru(), "hata.log"),
                      "a", encoding="utf-8") as f:
                f.write(f"{datetime.now().isoformat()} pragma: {', '.join(satirlar)}\n")
                if uyarilar:
                    f.write(f"{datetime.now().isoformat()} UYARI - beklenmeyen "
                            f"pragma: {'; '.join(uyarilar)}\n")
        except Exception:
            pass  # log yazılamazsa açılışı engelleme — pragma'lar zaten okundu

    def _kategorileri_getir(self, tur):
        return [r[0] for r in self.db.execute(
            "SELECT ad FROM kategoriler WHERE tur=? ORDER BY ad", (tur,))]

    # ------------------------------------------------------------ Sütun genişlikleri
    def _kolon_genislikleri_yukle(self):
        varsayilan = {i: ms for i, (_, _, ms, _) in enumerate(IZGARA_KOLONLAR, start=1)}
        satir = self.db.execute(
            "SELECT deger FROM ayarlar WHERE anahtar='kolon_genislikleri'").fetchone()
        if not satir or not satir[0]:
            return varsayilan
        try:
            degerler = [int(x) for x in satir[0].split(",")]
            if len(degerler) != len(IZGARA_KOLONLAR):
                return varsayilan
            return {i: max(30, w) for i, w in enumerate(degerler, start=1)}
        except ValueError:
            return varsayilan

    def _kolon_genislikleri_kaydet(self):
        deger = ",".join(str(self._kolon_genislikleri[i])
                         for i in range(1, len(IZGARA_KOLONLAR) + 1))
        self.db.execute("INSERT OR REPLACE INTO ayarlar (anahtar, deger) "
                        "VALUES ('kolon_genislikleri', ?)", (deger,))
        self.db.commit()

    # ------------------------------------------------------------ Stil
    def _stil(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=FG, font=FONT)
        st.configure("Treeview", background=PANEL, foreground=FG,
                     fieldbackground=PANEL, rowheight=30, borderwidth=0, font=FONT)
        st.configure("Treeview.Heading", background=SURFACE, foreground=FG,
                     font=FONT_B, relief="flat", padding=6)
        st.map("Treeview.Heading", background=[("active", SURF2)])
        st.map("Treeview", background=[("selected", BLUE)],
               foreground=[("selected", BTN_FG)])
        st.configure("TCombobox", fieldbackground=SURFACE, background=SURFACE,
                     foreground=FG, arrowcolor=FG, borderwidth=1,
                     bordercolor=SURF2, lightcolor=SURFACE, darkcolor=SURFACE,
                     padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", SURFACE)],
               foreground=[("readonly", FG)])
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background=PANEL, foreground=MUTED,
                     padding=(18, 8), font=FONT_B, borderwidth=0)
        st.map("TNotebook.Tab", background=[("selected", SURFACE), ("active", SURF2)],
               foreground=[("selected", FG), ("active", FG)])
        # Sekme seçilince odak çerçevesiyle küçülmesin diye "focus" katmanını kaldırıyoruz
        st.layout("TNotebook.Tab", [
            ("Notebook.tab", {"sticky": "nswe", "children": [
                ("Notebook.padding", {"sticky": "nswe", "children": [
                    ("Notebook.label", {"sticky": ""})
                ]})
            ]})
        ])
        # Kategori listesi: satır başına ekstra dikey boşluk için özel rowheight
        st.configure("Kategori.Treeview", background=SURFACE, foreground=FG,
                     fieldbackground=SURFACE, rowheight=34, borderwidth=0, font=FONT)
        st.map("Kategori.Treeview", background=[("selected", BLUE)],
               foreground=[("selected", BTN_FG)])
        # Modern, ince, ok düğmesiz kaydırma çubuğu (tüm ttk.Scrollbar'lar için)
        st.configure("Vertical.TScrollbar", background=SURF2, troughcolor=BG,
                     bordercolor=BG, arrowcolor=BG, arrowsize=0, borderwidth=0,
                     relief="flat", width=10)
        st.map("Vertical.TScrollbar", background=[("active", MUTED)])
        self.option_add("*TCombobox*Listbox*Background", SURFACE)
        self.option_add("*TCombobox*Listbox*Foreground", FG)
        self.option_add("*TCombobox*Listbox*selectBackground", BLUE)
        self.option_add("*TCombobox*Listbox*selectForeground", BTN_FG)
        self.option_add("*TCombobox*Listbox*Font", FONT)

    def _entry(self, parent, **kw):
        # width=1: hücre içi düzenleyicilerin "doğal" (istenen) genişliği küçük
        # kalsın diye — yoksa Entry'nin varsayılan 20 karakterlik isteği dar
        # sütunları geçici olarak genişletip editör kapanınca eski haline
        # dönmesine (titreşim) yol açıyordu. sticky="nsew" zaten hücreyi dolduruyor.
        kw.setdefault("width", 1)
        e = tk.Entry(parent, bg=SURFACE, fg=FG, insertbackground=FG,
                     relief="flat", font=FONT, highlightthickness=1,
                     highlightbackground=SURF2, highlightcolor=BLUE, **kw)
        return self._tr_bagla(e)

    def _btn(self, parent, text, cmd, renk=None, fg_renk=None):
        kenar = SURF2 if renk == SURFACE else None  # nötr düğmeler ince kenarlıkla ayrılsın
        return YuvarlakButon(parent, text=text, command=cmd,
                            bg=renk or BLUE, fg=fg_renk or BTN_FG,
                            activebackground=SURF2, activeforeground=FG,
                            font=FONT_B, padx=14, pady=7, border=kenar)

    # ------------------------------------------------------------ Arayüz
    def _arayuz(self):
        # Tema değişiminde eski widget referansları kalmasın: sorgu ekranı
        # kurulmadan önce _kat_listesini_yenile çağrılırsa "bad window path"
        # hatası oluyordu. Bu öznitelikler _sorgu_arayuzu_kur içinde tekrar
        # oluşacak.
        for oz in ("_sorgu_kat_frame", "_sorgu_liste", "_sorgu_kayitli"):
            self.__dict__.pop(oz, None)

        # ---- Sol panel: logo, kategori yönetimi, yedek ve tema
        sol = tk.Frame(self, bg=PANEL, width=270)
        sol.pack(side="left", fill="y")
        sol.pack_propagate(False)

        tk.Label(sol, text="💰 Cüzdan", bg=PANEL, fg=FG,
                 font=("Segoe UI", 18, "bold")).pack(pady=(20, 2))
        tk.Label(sol, text="Gelir Gider Takibi", bg=PANEL, fg=MUTED,
                 font=FONT).pack(pady=(0, 0))
        tk.Label(sol, text=f"sürüm {SURUM}", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8)).pack(pady=(0, 6))
        # Yeni/bilmeyen kullanıcı ilk açtığında rehberi hemen görsün diye
        # düğme en üstte, logonun hemen altında — F1 kısayolını bilmeyen de bulsun.
        self._btn(sol, "❓  Yardım (F1)", self._yardim_ac,
                  SURFACE, FG).pack(pady=(0, 14), padx=16, fill="x")

        # Alt düğmeler (tema + geri yükle) önce yerleşsin ki kategori paneli
        # ortada kalan alanı doldursun
        tema_metni = ("☀  Açık Temaya Geç" if self.tema == "koyu"
                      else "🌙  Koyu Temaya Geç")
        self._btn(sol, tema_metni, self._tema_degistir,
                  SURFACE, FG).pack(side="bottom", fill="x", padx=16, pady=(10, 16))
        self._btn(sol, "⟲  Yedekten Geri Yükle", self._geri_yukle,
                  SURFACE, FG).pack(side="bottom", fill="x", padx=16, pady=(10, 10))
        # Otomatik yedekler veritabanıyla AYNI diskte durur; disk ölürse ikisi
        # de gider. Bu düğme güncel veritabanını kullanıcının seçtiği yere
        # (USB, bulut klasörü) kopyalar — dış güvenlik yedeği.
        self._btn(sol, "⬇  Yedeği Dışa Aktar", self._yedek_disa_aktar,
                  SURFACE, FG).pack(side="bottom", fill="x", padx=16, pady=(10, 0))

        # -- Kategori yönetimi
        self.kat_tur = "Gider"
        tk.Label(sol, text="Kategoriler", bg=PANEL, fg=FG, font=FONT_B,
                 anchor="w").pack(fill="x", padx=16, pady=(4, 4))

        tur_f = tk.Frame(sol, bg=PANEL)
        tur_f.pack(fill="x", padx=16)
        self.b_kat_gelir = YuvarlakButon(tur_f, text="Gelir", font=FONT_B, pady=4,
                                        bg=SURFACE, fg=MUTED, border=SURF2,
                                        command=lambda: self._kat_tur_sec("Gelir"))
        self.b_kat_gider = YuvarlakButon(tur_f, text="Gider", font=FONT_B, pady=4,
                                        bg=SURFACE, fg=MUTED, border=SURF2,
                                        command=lambda: self._kat_tur_sec("Gider"))
        self.b_kat_gelir.pack(side="left", expand=True, fill="x", padx=(0, 2))
        self.b_kat_gider.pack(side="left", expand=True, fill="x", padx=(2, 0))

        liste_panel = YuvarlakPanel(sol, bg=SURFACE, radius=8)
        liste_panel.pack(fill="both", expand=True, padx=16, pady=(6, 0))
        # Kategori listesi: satır başına dikey boşluğu ttk stiliyle (rowheight)
        # denetleyebilmek için tk.Listbox yerine tek sütunlu bir Treeview kullanılır
        self.kat_liste = ttk.Treeview(liste_panel.ic, show="tree", selectmode="browse",
                                      style="Kategori.Treeview")
        # Izgaradaki gibi şeritli satırlar — uzun kategori listesinde satır takibi kolaylaşsın
        self.kat_liste.tag_configure("tek", background=SURFACE, foreground=FG)
        self.kat_liste.tag_configure("cift", background=ZEBRA, foreground=FG)
        # Windows kuralına göre çift tıklama = varsayılan eylem (Düzenle),
        # sağ tık ise Düzenle/Sil menüsünü açar. Sağ tıklanan öğe menü
        # gösterilmeden önce seçilir ki komut hep doğru kategoride çalışsın.
        self.kat_liste.bind("<Double-Button-1>", lambda e: self._kat_duzenle())
        self.kat_liste.bind("<Return>", lambda e: self._kat_duzenle())
        self.kat_liste.bind("<Button-3>", self._kat_sag_tik)
        self._kat_menusu = tk.Menu(self, tearoff=0, bg=SURFACE, fg=FG,
                                   activebackground=BLUE, activeforeground=BTN_FG,
                                   font=FONT)
        self._kat_menusu.add_command(label="✎ Düzenle", command=self._kat_duzenle)
        self._kat_menusu.add_separator()
        self._kat_menusu.add_command(label="🗑 Sil", command=self._kat_sil)
        kat_sb = ttk.Scrollbar(liste_panel.ic, orient="vertical", command=self.kat_liste.yview)
        self.kat_liste.configure(yscrollcommand=kat_sb.set)
        self.kat_liste.pack(side="left", fill="both", expand=True)
        kat_sb.pack(side="right", fill="y")

        ekle_f = tk.Frame(sol, bg=PANEL)
        ekle_f.pack(fill="x", padx=16, pady=(6, 0))
        self.e_kat = self._entry(ekle_f)
        self.e_kat.pack(side="left", fill="x", expand=True, ipady=3)
        self.e_kat.bind("<Return>", lambda e: self._kat_ekle())
        YuvarlakButon(ekle_f, text="＋", command=self._kat_ekle, bg=GREEN, fg=BTN_FG,
                     font=FONT_B, padx=10, pady=4).pack(side="left", padx=(4, 0))
        # İpucu: kategori düzenleme/silme sağ tık menüsünden (Windows kuralı).
        # Ayrı düğme kalabalık yaratıyordu; sağ tık zaten kayıt ızgarasında da var.
        tk.Label(sol, text="Düzenlemek için sağ tıklayın", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "italic")).pack(pady=(6, 10))

        self._kat_tur_sec("Gider")

        # ---- Sağ taraf
        sag = tk.Frame(self, bg=BG)
        sag.pack(side="left", fill="both", expand=True, padx=16, pady=14)

        # Özet kartları — grid + uniform: pencere daralınca/genişleyince
        # üçü de EŞİT pay alsın diye. Önceden pack(side="left", expand=True)
        # kullanılıyordu; pack, alan yetmeyince paketleme sırasına göre
        # dağıtır — SONRA paketlenen (Bakiye) diğerleri kendi doğal
        # genişliğini koruyana kadar orantısız küçülüyordu (doğrulandı).
        kartlar = tk.Frame(sag, bg=BG)
        kartlar.pack(fill="x", pady=(0, 12))
        self.l_gelir = self._kart(kartlar, 0, "Toplam Gelir", GREEN)
        self.l_gider = self._kart(kartlar, 1, "Toplam Gider", RED)
        self.l_bakiye = self._kart(kartlar, 2, "Bakiye", BLUE)

        # Sekmeler (ay sekmeleriyle aynı düz düğme tarzı; ttk.Notebook kullanılmıyor)
        ust_bar = tk.Frame(sag, bg=BG)
        ust_bar.pack(fill="x")
        sekme_konteyner = tk.Frame(sag, bg=BG)
        sekme_konteyner.pack(fill="both", expand=True)
        sekme_konteyner.rowconfigure(0, weight=1)
        sekme_konteyner.columnconfigure(0, weight=1)

        tab_kayit = tk.Frame(sekme_konteyner, bg=BG)
        tab_yil = tk.Frame(sekme_konteyner, bg=BG)
        tab_grafik = tk.Frame(sekme_konteyner, bg=BG)
        tab_sorgu = tk.Frame(sekme_konteyner, bg=BG)
        for f in (tab_kayit, tab_yil, tab_grafik, tab_sorgu):
            f.grid(row=0, column=0, sticky="nsew")
        self._tab_kayit = tab_kayit
        self._tab_yil, self._tab_grafik, self._tab_sorgu = tab_yil, tab_grafik, tab_sorgu

        self.ust_sekmeleri = {}
        for etiket, cerceve in (("Kayıtlar", tab_kayit), ("Yıllık Özet", tab_yil),
                                ("Grafik", tab_grafik), ("Sorgu", tab_sorgu)):
            b = self._sekme_dugmesi(ust_bar, etiket, lambda c=cerceve: self._ust_sekme_sec(c))
            b.pack(side="left")
            self.ust_sekmeleri[cerceve] = b
        self._ust_sekme_sec(tab_kayit)

        # -- Yıl / Ay sekmeleri (düz düğmelerle; ttk.Notebook'un küçülme/gecikme
        # sorunlarından kaçınmak için)
        self.yil_sirasi = []
        self.yil_dugmeleri = {}
        self.ay_dugmeleri = {}
        self.ay_gorunur = []
        bugun = date.today()
        self.secili_yil = bugun.year
        self.secili_ay = bugun.month
        self._yil_son_ay = {}  # yil -> o yılda en son seçilen ay (0 = Tüm Yıl)

        self.yil_bar = tk.Frame(tab_kayit, bg=BG)
        self.yil_bar.pack(fill="x", pady=(10, 0))
        self.ay_bar = tk.Frame(tab_kayit, bg=BG)
        self.ay_bar.pack(fill="x")

        self._arti_dugmesi_olustur()
        yillar_db = {int(r[0][:4]) for r in self.db.execute(
            "SELECT DISTINCT substr(tarih, 1, 4) FROM kayitlar")}
        for y in sorted(yillar_db | self._ekstra_yillari_yukle() | {bugun.year}):
            self._yil_dugmesi_ekle(y)

        # Ay düğmelerinin hepsi baştan oluşturulur (widget'lar her zaman var),
        # ama yalnızca seçili yıl için "gerçekleşmiş" olanlar paketlenir —
        # _ay_bar_yenile karar verir. Kurulumda/ilk açılışta henüz gelmemiş
        # ayların hepsini birden göstermek kafa karıştırıyordu.
        for i, ay_adi in enumerate(AYLAR, start=1):
            b = self._sekme_dugmesi(self.ay_bar, ay_adi, lambda a=i: self._ay_sec(a))
            b.bind("<Button-3>", lambda e, a=i: self._ay_sag_tik(a))
            self.ay_dugmeleri[i] = b
        self._ay_arti_dugmesi_olustur()
        # 0 = "Tüm Yıl": ay kısıtı kalkar, seçili yılın tamamı listelenir —
        # gizli ay mekanizmasından muaf, her zaman görünür
        self.ay_dugmeleri[0] = self._sekme_dugmesi(
            self.ay_bar, "Tüm Yıl", lambda: self._ay_sec(0))
        self._ay_bar_yenile()

        self._sekmeleri_boya()

        # -- Filtre çubuğu
        filtre = tk.Frame(tab_kayit, bg=BG)
        filtre.pack(fill="x", pady=(10, 8))

        tk.Label(filtre, text="Tür:", bg=BG, fg=MUTED, font=FONT_B).pack(side="left")
        self.f_tur = ttk.Combobox(filtre, state="readonly", width=8, font=FONT,
                                  values=["Tümü", "Gelir", "Gider"])
        self.f_tur.set("Tümü")
        self.f_tur.pack(side="left", padx=(4, 12))

        tk.Label(filtre, text="Kategori:", bg=BG, fg=MUTED, font=FONT_B).pack(side="left")
        self.f_kategori = ttk.Combobox(filtre, state="readonly", width=12, font=FONT)
        self.f_kategori.pack(side="left", padx=(4, 12))

        tk.Label(filtre, text="Ara:", bg=BG, fg=MUTED, font=FONT_B).pack(side="left")
        self.f_ara_var = tk.StringVar(self)
        self.f_ara = self._entry(filtre, width=16, textvariable=self.f_ara_var)
        self.f_ara.pack(side="left", padx=(4, 0), ipady=3)
        # ✕ temizle: aramayı boşaltır (Excel'deki gibi tümünü elle silmeye gerek
        # kalmasın). StringVar izlemesi zaten listeyi tazeler.
        self.f_ara_temizle = YuvarlakButon(
            filtre, text="✕", command=lambda: self.f_ara_var.set(""),
            bg=SURFACE, fg=MUTED, activebackground=SURF2, activeforeground=FG,
            font=FONT_B, padx=7, pady=3, border=SURF2)
        self.f_ara_temizle.pack(side="left", padx=(3, 4))
        # Ctrl+F: nerede olursak olalım aramaya odaklan ve içeriği seç (Excel/
        # tarayıcı alışkanlığı). bind_all uygulama genelinde çalışır.
        self.bind_all("<Control-f>", self._aramaya_odaklan)
        self.bind_all("<Control-F>", self._aramaya_odaklan)
        self.bind_all("<F1>", self._yardim_ac)

        for w in (self.f_tur, self.f_kategori):
            w.bind("<<ComboboxSelected>>", lambda e: self.listele())
        # Aramada 250 ms bekleyip listele: kullanıcı yazarken her tuşta 4000
        # satırın tamamını yeniden çizmek 30+ saniye takılmaya yol açıyordu.
        # Debounce arama gecikmesini kullanıcı için görünmez tutar.
        # Tetikleyici KeyRelease değil StringVar izlemesi: tuş olayı üretmeyen
        # değişiklikler (fare ile yapıştırma vb.) de listeyi tazelesin.
        self._arama_isi = None
        self.f_ara_var.trace_add(
            "write", lambda *_a: self._arama_bekleyip_listele())

        self._btn(filtre, "🗑 Sil", self.sil, RED).pack(side="right", padx=(6, 0))
        self._btn(filtre, "📊 Excel'e Aktar", self.excel_aktar,
                  SURFACE, FG).pack(side="right")

        # -- Excel benzeri ızgara: gerçek hücre çizgileri (izgara zemini çizgi
        # rengindedir, hücreler 1px boşlukla yerleşince aralarında çizgi oluşur)
        izg_dis = YuvarlakPanel(tab_kayit, bg=SURF2, radius=8)
        izg_dis.pack(fill="both", expand=True)

        # Bakiye çubuğu kaydırma alanının DIŞINDA, en altta sabit durur —
        # yukarı/aşağı kaydırma onu etkilemez
        self.bakiye_bar = tk.Frame(izg_dis.ic, bg=SURF2)
        self.bakiye_bar.pack(side="bottom", fill="x")
        self.bakiye_hucre = {}       # sütun -> Label (sabit Bakiye satırı)

        izg_sb = ttk.Scrollbar(izg_dis.ic, orient="vertical")
        izg_sb.pack(side="right", fill="y")
        # bakiye_bar tüm genişliği kaplar ama kaydırma çubuğu izg_canvas'ın
        # genişliğinden düşer; 6. (boş) sütun bu farkı emerek sütunların
        # yukarıdaki ızgarayla piksel piksel hizalı kalmasını sağlar
        izg_sb.bind("<Configure>", lambda e: self.bakiye_bar.grid_columnconfigure(
            6, minsize=e.width))
        self.bakiye_bar.grid_columnconfigure(6, minsize=10, weight=0)
        self.izg_canvas = tk.Canvas(izg_dis.ic, bg=BG, highlightthickness=0,
                                    yscrollcommand=izg_sb.set)
        izg_sb.configure(command=self.izg_canvas.yview)
        self.izg_canvas.pack(side="left", fill="both", expand=True)
        self.izgara = tk.Frame(self.izg_canvas, bg=SURF2)
        self._izg_win = self.izg_canvas.create_window((0, 0), window=self.izgara,
                                                      anchor="nw")
        self.izgara.bind("<Configure>", lambda e: self.izg_canvas.configure(
            scrollregion=self.izg_canvas.bbox("all")))
        self.izg_canvas.bind("<Configure>", lambda e: self.izg_canvas.itemconfigure(
            self._izg_win, width=e.width))
        # Tekerlek bağı kalıcı olarak bir kez kurulur; hangi widget'ın üzerinde
        # olduğumuza işleyicinin kendisi karar verir. Önceki Enter/Leave +
        # unbind_all yaklaşımı uygulama genelindeki TÜM tekerlek bağlarını
        # siliyordu.
        self.bind_all("<MouseWheel>", self._izg_tekerlek)
        self.izgara.grid_columnconfigure(0, minsize=40, weight=0)
        self.bakiye_bar.grid_columnconfigure(0, minsize=40, weight=0)
        for i, (_, _, _, wt) in enumerate(IZGARA_KOLONLAR, start=1):
            self.izgara.grid_columnconfigure(i, minsize=self._kolon_genislikleri[i], weight=wt)
            self.bakiye_bar.grid_columnconfigure(i, minsize=self._kolon_genislikleri[i], weight=wt)

        self._aktif_ed = None        # açık hücre düzenleyicisi
        self._aktif_hucre = None     # (satır, sütun) — seçili (aktif) hücre
        self._secim_kipi = "hucre"   # "hucre" | "satir" | "satir_araligi" | "sutun" | "hepsi"
        self._vurgulu_hucreler = set()  # o an boyalı hücreler (hızlı temizleme için)
        self.hucre = {}              # (r, c) -> Label
        self.satir_dbid = {}         # veri satırı r -> veritabanı id (yoksa None)
        self.satir_tur = {}          # veri satırı r -> "Gelir"/"Gider"/None
        self._veri_satir_sirasi = [] # veri satırlarının görsel sırası
        self._satir_no = {}          # r -> 1 tabanlı satır numarası (O(1) arama)
        self._gecersiz_satirlar = {} # r -> kaydedilmeme gerekçesi
        self._secili_satir = None    # silme için seçili satır
        self._secili_sutun = None    # başlığı vurgulanan sütun
        self._satir_araligi_capa = None      # Shift+Click aralığının başlangıcı
        self._secili_araligi_satirlari = []  # kip="satir_araligi" iken seçili satırlar
        self._sonraki_r = 2
        # "varsayilan" | "tutar_azalan" | "tutar_artan" — Tutar başlığına çift
        # tıklamak değiştirir, Sıra başlığına tıklamak varsayılana döndürür.
        self._siralama = "varsayilan"

        # Izgara klavye odağını alabilsin; tuşlar SADECE bu canvas'a bağlanır ki
        # üstteki arama kutusu ve filtre combobox'ları etkilenmesin
        self.izg_canvas.configure(takefocus=1)
        self.izg_canvas.bind("<Key>", self._izgara_tus)
        self.izg_canvas.bind("<Control-c>", self._hucre_kopyala)
        self.izg_canvas.bind("<Control-C>", self._hucre_kopyala)
        self.izg_canvas.bind("<Control-v>", self._hucre_yapistir)
        self.izg_canvas.bind("<Control-V>", self._hucre_yapistir)
        self.izg_canvas.bind("<Control-z>", self._geri_al)
        self.izg_canvas.bind("<Control-Z>", self._geri_al)
        self.izg_canvas.bind("<Control-y>", self._yinele)
        self.izg_canvas.bind("<Control-Y>", self._yinele)
        self.izg_canvas.bind("<Button-1>", lambda e: self.izg_canvas.focus_set())

        self._sag_tik_menu = tk.Menu(self, tearoff=0, bg=SURFACE, fg=FG,
                                     activebackground=RED, activeforeground=BTN_FG,
                                     font=FONT)
        self._sag_tik_menu.add_command(label="🗑 Kaydı Sil",
                                       command=lambda: self._kaydi_sil())

        # Kaydedilemeyen satırın gerekçesi buraya yazılır (bkz. _satir_gecersiz)
        self.durum_etiketi = tk.Label(tab_kayit, text="", bg=BG, fg=RED,
                                      font=("Segoe UI", 9, "bold"), justify="left",
                                      anchor="w", wraplength=900)
        self.durum_etiketi.pack(fill="x", pady=(6, 0))

        # -- Yıllık Özet
        yil_ust = tk.Frame(tab_yil, bg=BG)
        yil_ust.pack(fill="x", pady=(12, 6))
        YuvarlakButon(yil_ust, text="◀", command=lambda: self._yil_kaydir(-1),
                     bg=SURFACE, fg=FG, font=FONT_B, padx=10, pady=6, border=SURF2
                     ).pack(side="left", padx=(0, 6))
        self.yil_ozet_baslik = tk.Label(yil_ust, text="", bg=BG, fg=FG, font=FONT_HEAD)
        self.yil_ozet_baslik.pack(side="left")
        YuvarlakButon(yil_ust, text="▶", command=lambda: self._yil_kaydir(1),
                     bg=SURFACE, fg=FG, font=FONT_B, padx=10, pady=6, border=SURF2
                     ).pack(side="left", padx=(6, 0))
        self.yil_ozet_f = tk.Frame(tab_yil, bg=BG)
        self.yil_ozet_f.pack(fill="both", expand=True, padx=4)

        # -- Grafik
        grafik_ust = tk.Frame(tab_grafik, bg=BG)
        grafik_ust.pack(fill="x", pady=(10, 0))
        tk.Label(grafik_ust, text="Aralık:", bg=BG, fg=MUTED,
                 font=FONT_B).pack(side="left", padx=(6, 8))
        self.grafik_aralik = 6
        self.grafik_dugmeleri = {}
        for etiket, ay in (("Son 3 Ay", 3), ("Son 6 Ay", 6),
                           ("Son 1 Yıl", 12), ("Tümü", 999)):
            b = YuvarlakButon(grafik_ust, text=etiket, font=FONT_B, padx=12, pady=4,
                              bg=PANEL, fg=MUTED, activebackground=SURF2,
                              activeforeground=FG, border=SURF2,
                              command=lambda a=ay: self._grafik_aralik_sec(a))
            b.pack(side="left", padx=(0, 6))
            self.grafik_dugmeleri[ay] = b
        self._grafik_dugme_boya()

        # Grafik kipi: aylık trend (gelir/gider çubukları) ya da kategori
        # dağılımı ("param nereye gidiyor?"). Aralık düğmeleri her kipte geçerli.
        grafik_kip_bar = tk.Frame(tab_grafik, bg=BG)
        grafik_kip_bar.pack(fill="x", pady=(8, 0))
        tk.Label(grafik_kip_bar, text="Görünüm:", bg=BG, fg=MUTED,
                 font=FONT_B).pack(side="left", padx=(6, 8))
        self.grafik_kip = "trend"
        self.grafik_kip_dugmeleri = {}
        for etiket, kip in (("Aylık Trend", "trend"),
                            ("Gider Dağılımı", "gider"),
                            ("Gelir Dağılımı", "gelir")):
            b = YuvarlakButon(grafik_kip_bar, text=etiket, font=FONT_B,
                              padx=12, pady=4, bg=PANEL, fg=MUTED,
                              activebackground=SURF2, activeforeground=FG,
                              border=SURF2,
                              command=lambda k=kip: self._grafik_kip_sec(k))
            b.pack(side="left", padx=(0, 6))
            self.grafik_kip_dugmeleri[kip] = b
        self._grafik_kip_boya()

        self.grafik = tk.Canvas(tab_grafik, bg=BG, highlightthickness=0)
        self.grafik.pack(fill="both", expand=True, padx=10, pady=10)
        self.grafik.bind("<Configure>", lambda e: self.grafik_ciz())

        # -- Sorgu (gelişmiş filtre)
        self._sorgu_arayuzu_kur(tab_sorgu)

    # ------------------------------------------------------------ Yardım
    def _yardim_ac(self, event=None):
        """F1 ya da sol panelin 'Yardım' düğmesi: kaydırılabilir, salt okunur
        bir kullanım kılavuzu penceresi açar. Zaten açıksa yeniden kurmak
        yerine öne getirir (F1'e üst üste basınca çoğalmasın)."""
        mevcut = getattr(self, "_yardim_pencere", None)
        if mevcut is not None and mevcut.winfo_exists():
            mevcut.lift()
            mevcut.focus_set()
            return "break"

        win = tk.Toplevel(self)
        self._yardim_pencere = win
        win.title("Cüzdan — Kullanım Kılavuzu")
        win.geometry("760x680")
        win.minsize(520, 380)
        win.configure(bg=BG)
        win.transient(self)
        win.bind("<Escape>", lambda e: win.destroy())

        ust = tk.Frame(win, bg=BG)
        ust.pack(fill="x", padx=18, pady=(16, 4))
        tk.Label(ust, text="📖 Cüzdan Kullanım Kılavuzu", bg=BG, fg=FG,
                 font=FONT_HEAD).pack(side="left")
        self._btn(ust, "Kapat (Esc)", win.destroy, SURFACE, FG).pack(side="right")

        govde = YuvarlakPanel(win, bg=SURFACE, radius=8)
        govde.pack(fill="both", expand=True, padx=18, pady=(10, 18))
        sb = ttk.Scrollbar(govde.ic, orient="vertical")
        metin = tk.Text(govde.ic, bg=SURFACE, fg=FG, font=FONT, wrap="word",
                        relief="flat", padx=16, pady=14, highlightthickness=0,
                        yscrollcommand=sb.set, cursor="arrow", spacing2=2)
        sb.configure(command=metin.yview)
        sb.pack(side="right", fill="y")
        metin.pack(side="left", fill="both", expand=True)

        metin.tag_configure("h1", font=("Segoe UI", 14, "bold"), foreground=BLUE,
                            spacing1=16, spacing3=8)
        metin.tag_configure("h2", font=FONT_B, foreground=FG, spacing1=10, spacing3=3)
        metin.tag_configure("govde", font=FONT, foreground=FG, spacing3=2)
        metin.tag_configure("tus", font=("Consolas", 10, "bold"), foreground=GREEN)
        metin.tag_configure("madde", font=FONT, foreground=FG, lmargin1=18,
                            lmargin2=18, spacing3=2)

        self._yardim_icerigi_yaz(metin)
        metin.config(state="disabled")
        # Fare tekerleği bu pencerede yalnızca metni kaydırsın (uygulama
        # genelindeki _izg_tekerlek bağı ana pencereye ait, buraya karışmaz)
        metin.bind("<MouseWheel>", lambda e: metin.yview_scroll(
            int(-e.delta / 120), "units"))

        win.after(10, lambda: (win.lift(), win.focus_set()))
        return "break"

    def _yardim_icerigi_yaz(self, m):
        """Kılavuz metnini bölüm bölüm Text widget'ına yazar."""
        def baslik(t):
            m.insert("end", t + "\n", "h1")

        def altbaslik(t):
            m.insert("end", t + "\n", "h2")

        def govde(t):
            m.insert("end", t + "\n", "govde")

        def madde(t):
            m.insert("end", "•  " + t + "\n", "madde")

        def kisayol(tus, aciklama):
            m.insert("end", "  ")
            m.insert("end", tus, "tus")
            m.insert("end", "   " + aciklama + "\n", "govde")

        baslik("Genel Bakış")
        govde("Cüzdan, gelir ve giderlerinizi Excel'e benzer bir tabloya "
              "girip takip etmenizi sağlayan basit bir masaüstü programıdır. "
              "Tüm veriler bilgisayarınızda (%APPDATA%\\Cuzdan klasöründe) "
              "saklanır, internete hiçbir şey gönderilmez.")

        baslik("1. Kayıt Girişi (Kayıtlar Sekmesi)")
        govde("Izgara Excel gibi çalışır. Bir hücreye tıklayıp doğrudan "
              "yazmaya başlayabilir, ya da çift tıklayıp/F2'ye basıp "
              "düzenleyebilirsiniz.")
        madde("Tarih: GG.AA.YYYY biçiminde yazılır (örn. 15.03.2026). "
              "Yalnızca rakam ve nokta girilebilir; 1950 öncesi ya da "
              "bugünden onlarca yıl sonrası gibi makul olmayan bir yıl "
              "girilirse ayrı bir uyarı penceresiyle bildirilir. Hücreye "
              "ÇİFT TIKLAMAK, içeriğine bakmaksızın günün tarihini girer.")
        madde("Tür: 'Gelir' ya da 'Gider' — açılır listeden seçilir.")
        madde("Kategori: seçili türe göre listelenen kategorilerden biri.")
        madde("Açıklama: serbest metin.")
        madde("Tutar: nokta binlik, virgül kuruş ayırıcıdır — '1.500,50' "
              "1.500,50 ₺ demektir. Aşağıdaki '9. Tutar Yazım Kuralları' "
              "bölümüne bakın.")
        govde("Bir satırı tamamlayıp başka bir hücreye geçtiğinizde kayıt "
              "OTOMATİK olarak kaydedilir — ayrı bir 'Kaydet' düğmesi "
              "yoktur. Eksik ya da geçersiz bir satır KAYDEDİLMEZ ve satır "
              "numarası kırmızı '!' ile işaretlenir; gerekçesi ızgaranın "
              "altındaki durum çubuğunda görünür. Bir satırı yarım bırakıp "
              "başka bir satıra geçerseniz ayrıca bir uyarı penceresi de "
              "çıkar. Kaydı silmek için satır numarasına tıklayıp Delete'e "
              "basın ya da sağ tık menüsünü kullanın.")

        baslik("2. Klavye Kısayolları")
        altbaslik("Gezinme")
        kisayol("↑ ↓ ← →", "hücreler arası gezinme")
        kisayol("Tab / Shift+Tab", "yan hücreye geç (satır sonunda alt satıra sarar)")
        kisayol("Enter / Shift+Enter", "alt / üst satıra geç")
        kisayol("Home / End", "satır başı / sonu (Ctrl ile tablo başı/sonu)")
        kisayol("Page Up / Page Down", "bir ekran yukarı / aşağı")
        kisayol("F2 ya da çift tıklama", "hücreyi düzenlemeye aç")
        altbaslik("Düzenleme")
        kisayol("Delete / BackSpace", "seçili hücreyi, satırı ya da sütunu temizle")
        kisayol("Ctrl+Z", "geri al (son 500 adım)")
        kisayol("Ctrl+Y", "yinele (geri alınanı tekrar uygula)")
        kisayol("Ctrl+C / Ctrl+V", "kopyala / yapıştır (Excel ile uyumlu blok yapıştırma)")
        kisayol("Ctrl+A", "geçerli listedeki tüm kayıtları seç")
        altbaslik("Genel")
        kisayol("Ctrl+F", "arama kutusuna atla")
        kisayol("F1", "bu kılavuzu aç")
        govde("Satır numarasına tıklamak tüm satırı, sütun başlığına "
              "tıklamak tüm sütunu seçer (Delete ile toplu silme için). "
              "Bir satır numarasına tıklayıp başka birine SHIFT ile "
              "tıklamak ikisi arasındaki tüm satırları seçer — Delete ile "
              "toplu siler, Ctrl+C ile toplu kopyalar, tek bir Ctrl+Z ile "
              "hepsi birden geri alınır.")

        baslik("3. Kategoriler")
        govde("Sol paneldeki kategori listesi seçili türe (Gelir/Gider) "
              "göre değişir. Yeni kategori eklemek için alttaki kutuya "
              "yazıp Enter'a basın ya da ＋ düğmesine tıklayın. Var olan "
              "bir kategoriyi yeniden adlandırmak ya da silmek için "
              "üzerine sağ tıklayın — yeniden adlandırma o kategoriyi "
              "kullanan TÜM kayıtları da otomatik olarak yeni ada taşır.")

        baslik("4. Arama, Filtreler ve Sekmeler")
        madde("Yıl/Ay sekmeleri: üstteki yıl ve ay düğmeleriyle gezinin; "
              "'Tüm Yıl' seçili ayı kaldırıp yılın tamamını gösterir. "
              "'+' düğmesiyle yeni bir yıl sekmesi eklenebilir.")
        madde("Tür / Kategori filtresi: ızgaranın üstündeki açılır "
              "listelerle sonuçları daraltın.")
        madde("Ara: yazdığınız metin açıklama ve kategori alanlarında "
              "aranır; arama kutusu doluyken ay/yıl sınırı geçici olarak "
              "kalkar ve TÜM kayıtlar taranır.")
        madde("Yıllık Özet sekmesi: seçili yılın ay ay gelir/gider/bakiye "
              "dökümünü, önceki yıllardan devreden bakiyeyi gösterir.")
        madde("Grafik sekmesi: 'Aylık Trend' (gelir/gider çubukları) ya da "
              "'Gider/Gelir Dağılımı' (kategori bazlı, en büyükten küçüğe) "
              "görünümleri arasında geçiş yapabilir, üstteki düğmelerle "
              "aralığı (Son 3/6 Ay, Son 1 Yıl, Tümü) seçebilirsiniz.")

        baslik("5. Sorgu Sekmesi (Gelişmiş Arama)")
        govde("Kayıtlar sekmesindeki basit filtrelerin ötesinde, tarih "
              "aralığı (hazır seçenekler ya da takvimle özel aralık), "
              "tür, birden çok kategori ve tutar aralığına göre arama "
              "yapmanızı sağlar.")
        madde("'Gelişmiş Filtreler ▾' başlığına tıklayarak Kategori ve "
              "Tutar aralığı filtrelerini açabilirsiniz; kapalıyken bu "
              "filtrelerden biri doluysa düğmede '• aktif' uyarısı çıkar.")
        madde("Sık kullandığınız bir sorguyu 💾 ile isim vererek "
              "kaydedebilir, 'Kayıtlı sorgu' listesinden tekrar "
              "yükleyebilir, ✕ ile silebilirsiniz.")
        madde("Sıfırla düğmesi tüm sorgu filtrelerini başlangıç durumuna "
              "döndürür.")

        baslik("6. Excel'e Aktarma")
        govde("Hem Kayıtlar hem Sorgu sekmesindeki '📊 Excel'e Aktar' "
              "düğmesi, o an ekranda görünen (filtrelenmiş) kayıtları "
              "toplam gelir/gider/bakiye özetiyle birlikte bir .xlsx "
              "dosyasına yazar. Büyük listelerde bu işlem arka planda "
              "yapılır, uygulama kilitlenmez.")

        baslik("7. Yedekleme ve Geri Yükleme")
        madde("Otomatik yedek: program günde bir kez (o gün ilk açılışta) "
              "veritabanının bir kopyasını %APPDATA%\\Cuzdan\\yedekler "
              "klasörüne alır; en son 7 yedek saklanır, daha eskiler "
              "otomatik silinir.")
        madde("'⬇ Yedeği Dışa Aktar': güncel veritabanının bir kopyasını "
              "istediğiniz konuma (USB, bulut klasörü vb.) kaydeder — "
              "dış bir güvenlik kopyası için önerilir.")
        madde("'⟲ Yedekten Geri Yükle': seçtiğiniz bir yedek dosyasını "
              "geçerli veriyle DEĞİŞTİRİR. Onay istemeden önce mevcut "
              "durumun bir güvenlik yedeği otomatik alınır.")
        govde("Kurtarma Modu: veritabanı dosyası açılışta bozuk bulunursa "
              "(ör. yarım kalmış bir kopyalama ya da disk hatası "
              "yüzünden), uygulama normal açılmaz — bozuk dosya SİLİNMEDEN "
              "'cuzdan.bozuk.<tarih>.db' olarak karantinaya alınır ve ayrı "
              "bir pencerede kayıtlı yedeklerinizden birini seçip geri "
              "yükleyebilir, ya da boş bir veritabanıyla baştan "
              "başlayabilirsiniz.")

        baslik("8. Tema")
        govde("Sol alttaki düğmeyle koyu/açık tema arasında geçiş "
              "yapabilirsiniz; seçiminiz hatırlanır.")

        baslik("9. Tutar Yazım Kuralları")
        govde("Nokta binlik, virgül kuruş ayırıcıdır (Türkçe yazım):")
        madde("1.500  →  1.500,00 ₺")
        madde("1.500,50  →  1.500,50 ₺")
        madde("1500  →  1.500,00 ₺")
        madde("1,5  →  1,50 ₺")
        madde("1.5  →  GEÇERSİZ (belirsiz olduğu için reddedilir — "
              "1,50 mi yoksa 1.500 mü belli değil)")

        baslik("10. Veriler Nerede Duruyor?")
        govde("%APPDATA%\\Cuzdan\\cuzdan.db — veritabanı\n"
              "%APPDATA%\\Cuzdan\\yedekler\\ — otomatik yedekler\n"
              "%APPDATA%\\Cuzdan\\hata.log — beklenmeyen bir hata olursa "
              "ayrıntı buraya yazılır.")

    def _kart(self, parent, kolon, baslik, renk):
        radius = 10
        # uniform="kart": aynı gruptaki tüm sütunlara Tk'nin KESİN olarak eşit
        # genişlik vermesini zorlar (yalnızca weight eşitliği alan yetmeyince
        # de eşit paylaşımı garanti etmiyordu, uniform ediyor).
        parent.grid_columnconfigure(kolon, weight=1, uniform="kart")
        k = YuvarlakPanel(parent, bg=PANEL, radius=radius)
        k.grid(row=0, column=kolon, sticky="nsew", padx=(0, 10))
        tk.Label(k.ic, text=baslik, bg=PANEL, fg=MUTED, font=FONT_B).pack(
            anchor="w", padx=8, pady=(10, 0))
        deger = tk.Label(k.ic, text="0,00 ₺", bg=PANEL, fg=renk, font=FONT_BIG)
        deger.pack(anchor="w", padx=8, pady=(2, 10))
        # Yükseklik, etiketlerin GERÇEK gerekli boyutundan hesaplanır (yazı tipi
        # ölçümüyle tahmin etmek Tk'nin kendi iç dolgusunu hesaba katmıyordu ve
        # büyük rakamların alt kısmının kesilmesine yol açıyordu)
        k.ic.update_idletasks()
        k.configure(height=2 * radius + k.ic.winfo_reqheight())
        return deger

    # ------------------------------------------------------------ Kategori Yönetimi
    def _kat_tur_sec(self, tur):
        self.kat_tur = tur
        # Hover renkleri de ayarlanmalı (bkz. _dugme_boya): yalnızca bg/fg
        # değiştirilince seçili düğme üzerine gelindiğinde kuruluştan kalma gri
        # renge dönüyor, pasif düğme ise hiç hover geri bildirimi vermiyordu.
        for b, renk in ((self.b_kat_gelir, GREEN), (self.b_kat_gider, RED)):
            if (b is self.b_kat_gelir) == (tur == "Gelir"):
                b.config(bg=renk, fg=BTN_FG,
                         activebackground=renk, activeforeground=BTN_FG)
            else:
                b.config(bg=SURFACE, fg=MUTED,
                         activebackground=SURF2, activeforeground=FG)
        self._kat_listesini_yenile()

    def _kat_listesini_yenile(self):
        self.kat_liste.delete(*self.kat_liste.get_children())
        for i, ad in enumerate(self._kategorileri_getir(self.kat_tur)):
            self.kat_liste.insert("", "end", iid=ad, text=ad,
                                  tags=("cift" if i % 2 else "tek",))
        # Sorgu ekranındaki kategori onay listesi de güncel kalsın
        if hasattr(self, "_sorgu_kat_frame"):
            self._sorgu_kategorileri_yenile()

    def _kat_ekle(self):
        ad = self._turkce_duzelt(self.e_kat.get().strip())
        if not ad:
            return
        # UNIQUE(tur, ad) SQLite'ta case-sensitive: "Market" varken "market"
        # eklemek eskiden aynı listede iki farklı kayıt üretiyordu. Türkçe
        # küçük harf karşılaştırmasıyla önceden yakalıyoruz.
        aday = tr_kucuk(ad)
        for mevcut in self._kategorileri_getir(self.kat_tur):
            if tr_kucuk(mevcut) == aday:
                messagebox.showinfo(
                    "Zaten var",
                    f"'{mevcut}' kategorisi bu türde zaten kayıtlı.")
                return
        self.db.execute("INSERT INTO kategoriler (tur, ad) VALUES (?, ?)",
                        (self.kat_tur, ad))
        self.db.commit()
        self.e_kat.delete(0, "end")
        self._kat_listesini_yenile()

    def _kat_sag_tik(self, event):
        """Sağ tık menüsü YALNIZCA önceden seçili öğe üzerinde açılır. Seçili
        değilse yalnızca seç — böylece yanlışlıkla tıklamayla açılmaz ve
        kullanıcı her zaman hangi kategori üzerinde işlem yapacağını görür."""
        oge = self.kat_liste.identify_row(event.y)
        if not oge:
            return
        if oge not in self.kat_liste.selection():
            # İlk sağ tık: kolaylık olsun diye öğeyi seç, ama menüyü açma.
            # Kullanıcı ikinci sağ tıkla (ya da sol tık + sağ tık) menüyü açar.
            self.kat_liste.selection_set(oge)
            self.kat_liste.focus(oge)
            return
        try:
            self._kat_menusu.tk_popup(event.x_root, event.y_root)
        finally:
            self._kat_menusu.grab_release()

    def _kat_duzenle(self):
        """Seçili kategoriyi yeniden adlandırır ve o kategoriyi kullanan tüm
        kayıtları da yeni ada taşır. Yeni ad aynı türde başka bir kategoriyle
        Türkçe küçük harf duyarlı olarak çakışıyorsa engellenir (aksi halde
        UNIQUE ihlali oluşurdu)."""
        sec = self.kat_liste.selection()
        if not sec:
            messagebox.showinfo(
                "Seçim Yok",
                "Yeniden adlandırmak için listeden bir kategori seçin.")
            return
        eski = sec[0]
        yeni = simpledialog.askstring(
            "Kategoriyi Yeniden Adlandır",
            f"'{eski}' kategorisinin yeni adı:", initialvalue=eski, parent=self)
        if yeni is None:
            return
        yeni = self._turkce_duzelt(yeni.strip())
        if not yeni or yeni == eski:
            return
        # Aynı türde başka bir kategoriye (harf duyarsız) çakışıyor mu?
        aday = tr_kucuk(yeni)
        for mevcut in self._kategorileri_getir(self.kat_tur):
            if mevcut != eski and tr_kucuk(mevcut) == aday:
                messagebox.showinfo(
                    "Zaten var",
                    f"'{mevcut}' kategorisi bu türde zaten kayıtlı.")
                return
        try:
            self.db.execute(
                "UPDATE kategoriler SET ad=? WHERE tur=? AND ad=?",
                (yeni, self.kat_tur, eski))
            self.db.execute(
                "UPDATE kayitlar SET kategori=? WHERE tur=? AND kategori=?",
                (yeni, self.kat_tur, eski))
        except sqlite3.IntegrityError as hata:
            self.db.rollback()
            messagebox.showerror(
                "Yeniden Adlandırılamadı",
                f"Yeniden adlandırma başarısız oldu:\n{hata}")
            return
        self.db.commit()
        self._kat_listesini_yenile()
        # Kayıtlardaki kategori değiştiği için ızgarayı ve filtreyi de tazele
        self.yenile()

    def _kat_sil(self):
        sec = self.kat_liste.selection()
        if not sec:
            messagebox.showinfo("Seçim Yok", "Silmek için listeden bir kategori seçin.")
            return
        ad = sec[0]
        if not messagebox.askyesno(
                "Kategoriyi Sil",
                f"'{ad}' kategorisi silinsin mi?\n"
                "(Mevcut kayıtlar etkilenmez, yalnızca listeden kaldırılır.)"):
            return
        self.db.execute("DELETE FROM kategoriler WHERE tur=? AND ad=?",
                        (self.kat_tur, ad))
        self.db.commit()
        self._kat_listesini_yenile()

    # ------------------------------------------------------------ Yedekleme
    def _geri_yukle(self):
        dosya = filedialog.askopenfilename(
            title="Yedek dosyası seçin", initialdir=yedek_klasoru(),
            filetypes=[("Cüzdan Yedeği", "*.db")])
        if not dosya:
            return
        # Geçerli bir Cüzdan veritabanı mı? Bozuk dosya kopyalandıktan sonra
        # anlaşılırsa mevcut veri gitmiş, arayüz de yarım kalmış oluyordu.
        try:
            test = sqlite3.connect(dosya)
            try:
                test.execute("SELECT COUNT(*) FROM kayitlar").fetchone()
            finally:
                test.close()
        except sqlite3.Error as hata:
            messagebox.showerror(
                "Geçersiz Yedek",
                f"Seçilen dosya geçerli bir Cüzdan yedeği değil:\n{hata}")
            return
        if not messagebox.askyesno(
                "Yedekten Geri Yükle",
                "Mevcut tüm veriler seçili yedekle değiştirilecek.\n"
                "Devam etmeden önce güvenlik yedeği alınacak. Devam edilsin mi?"):
            return
        self._yedek_al()  # mevcut durumu güvenceye al
        self.db.close()
        try:
            shutil.copy(dosya, veri_yolu())
        except Exception as hata:
            self.db = self._db_ac()
            messagebox.showerror("Geri Yüklenemedi", f"Dosya kopyalanamadı:\n{hata}")
            return
        self.db = self._db_ac()
        self._semayi_kur()
        # Geri alma geçmişi ESKİ veritabanına aittir: aynı id'ler geri
        # yüklenen dosyada başka kayıtlara denk gelebilir; Ctrl+Z/Ctrl+Y yanlış
        # kaydı siler ya da var olan id'ye INSERT deneyip hata fırlatırdı.
        self._geri_al_yigini.clear()
        self._yinele_yigini.clear()
        self._geri_al_grup = None

        # Ayarlar yedekten geldi: tema ve sütun genişlikleri de tazelenmeli
        self._kolon_genislikleri = self._kolon_genislikleri_yukle()
        satir = self.db.execute(
            "SELECT deger FROM ayarlar WHERE anahtar='tema'").fetchone()
        self.tema = satir[0] if satir else "koyu"
        tema_uygula(self.tema)

        self._arayuzu_yeniden_kur()
        self.yenile()
        messagebox.showinfo("Tamamlandı", "Veriler yedekten geri yüklendi.")

    def _yedek_disa_aktar(self):
        """Güncel veritabanının tutarlı bir kopyasını kullanıcının seçtiği yere
        yazar. sqlite backup kullanılır (düz dosya kopyası açık bir yazma
        işleminin ortasına denk gelip bozuk kopya üretebilir)."""
        oneri = f"cuzdan_yedek_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
        hedef = filedialog.asksaveasfilename(
            title="Yedeği farklı kaydet", defaultextension=".db",
            filetypes=[("Cüzdan Yedeği", "*.db")], initialfile=oneri)
        if not hedef:
            return
        try:
            # Bekleyen düzenlemeler diske insin ki kopya en güncel hali yansıtsın
            self._editoru_bitir()
            self.db.commit()
            self._db_yedekle_dosyaya(hedef)
        except Exception as hata:
            messagebox.showerror(
                "Dışa Aktarılamadı",
                f"Yedek kaydedilemedi:\n{type(hata).__name__}: {hata}")
            return
        messagebox.showinfo("Tamamlandı", f"Yedek kaydedildi:\n{hedef}")

    def _arayuzu_yeniden_kur(self):
        """Tüm arayüzü yıkıp güncel tema/renklerle baştan kurar. Hem tema
        değişimi hem yedekten geri yükleme bunu kullanır (ikisi de aynı
        'yık-yeniden çiz' dansını yapıyordu)."""
        for w in self.winfo_children():
            w.destroy()
        self.configure(bg=BG)
        self._stil()
        self._arayuz()

    # ------------------------------------------------------------ Yıl/Ay Sekmeleri
    def _sekme_dugmesi(self, parent, metin, komut):
        return YuvarlakButon(parent, text=metin, command=komut, font=FONT_B,
                            padx=14, pady=6, bg=PANEL, fg=MUTED,
                            activebackground=SURF2, activeforeground=FG,
                            border=SURF2)

    def _dugme_boya(self, b, secili):
        if secili:
            b.config(bg=BLUE, fg=BTN_FG, activebackground=BLUE, activeforeground=BTN_FG)
        else:
            b.config(bg=PANEL, fg=MUTED, activebackground=SURF2, activeforeground=FG)

    def _sekmeleri_boya(self):
        for y, b in self.yil_dugmeleri.items():
            self._dugme_boya(b, y == self.secili_yil)
        for a, b in self.ay_dugmeleri.items():
            self._dugme_boya(b, a == self.secili_ay)

    def _ust_sekme_sec(self, cerceve):
        cerceve.tkraise()
        for c, b in self.ust_sekmeleri.items():
            self._dugme_boya(b, c is cerceve)
        # İlgili sekme açılırken içeriğini tazele (hücre düzenlemeleri sırasında
        # bu ağır çizimleri sürekli yapmayıp yalnızca sekmeye geçince yeniliyoruz)
        if cerceve is self._tab_yil:
            self.yil_ozet_ciz()
        elif cerceve is self._tab_grafik:
            self.grafik_ciz()
        elif cerceve is self._tab_sorgu:
            self.sorguyu_calistir()

    def _ekstra_yillari_yukle(self):
        satir = self.db.execute(
            "SELECT deger FROM ayarlar WHERE anahtar='ekstra_yillar'").fetchone()
        if not satir or not satir[0]:
            return set()
        return {int(y) for y in satir[0].split(",") if y.strip()}

    def _ekstra_yil_kaydet(self, yil):
        yillar = self._ekstra_yillari_yukle()
        yillar.add(yil)
        deger = ",".join(str(y) for y in sorted(yillar))
        self.db.execute("INSERT OR REPLACE INTO ayarlar (anahtar, deger) "
                        "VALUES ('ekstra_yillar', ?)", (deger,))
        self.db.commit()

    def _yil_dugmesi_ekle(self, yil):
        if yil in self.yil_sirasi:
            return
        konum = bisect.bisect_left(self.yil_sirasi, yil)
        b = self._sekme_dugmesi(self.yil_bar, str(yil), lambda y=yil: self._yil_sec(y))
        b.bind("<Button-3>", lambda e, y=yil: self._yil_sag_tik(y))
        self.yil_sirasi.insert(konum, yil)
        self.yil_dugmeleri[yil] = b
        self._yil_bar_yenile()

    def _yil_bar_yenile(self):
        for w in self.yil_bar.winfo_children():
            w.pack_forget()
        for y in self.yil_sirasi:
            self.yil_dugmeleri[y].pack(side="left")
        self.arti_dugme.pack(side="left")

    def _yil_sekmelerini_temizle(self, yillar_db):
        """_yil_dugmesi_ekle salt-ekler, hiç silmez — bir yılın SON kaydı
        silindiğinde (ya da yanlışlıkla girilip düzeltilen bir tarih yüzünden
        bir an için oluşup sonra veri kalmayan bir yıl) o yılın sekmesi
        süresiz ekranda asılı kalıyordu. Burada gerekçesi kalmamış sekmeler
        kaldırılır: veri olan yıllar, '+' ile bilerek eklenmiş yıllar ve
        bugünün yılı HER ZAMAN kalır — yalnızca ÜÇÜNE de girmeyen bir sekme
        silinir."""
        gerekli = yillar_db | self._ekstra_yillari_yukle() | {date.today().year}
        silinecekler = [y for y in self.yil_sirasi if y not in gerekli]
        if not silinecekler:
            return
        for yil in silinecekler:
            konum = self.yil_sirasi.index(yil)
            self.yil_dugmeleri.pop(yil).destroy()
            self.yil_sirasi.pop(konum)
            if self.secili_yil == yil:
                if not self.yil_sirasi:  # hiç sekme kalmadıysa bugünün yılını geri getir
                    self._yil_dugmesi_ekle(date.today().year)
                self._yil_sec(self.yil_sirasi[min(konum, len(self.yil_sirasi) - 1)])
        self._yil_bar_yenile()

    def _arti_dugmesi_olustur(self):
        self.arti_dugme = self._sekme_dugmesi(self.yil_bar, "+", self._arti_tiklandi)
        self.arti_dugme.pack(side="left")

    def _arti_tiklandi(self):
        yeni_yil = (self.yil_sirasi[-1] if self.yil_sirasi else date.today().year) + 1
        self._yil_dugmesi_ekle(yeni_yil)
        self._ekstra_yil_kaydet(yeni_yil)
        self._yil_sec(yeni_yil)

    # ---- Ay sekmeleri: görünürlük kurulum/bugünün ayına göre kısıtlı
    def _ekstra_aylari_yukle(self):
        """'+' ile elle açılmış (yıl, ay) çiftlerini döndürür. Yıl bazlı
        _ekstra_yillari_yukle'nin ay karşılığı; tek satırda 'YYYY-AA,...'
        biçiminde saklanır."""
        satir = self.db.execute(
            "SELECT deger FROM ayarlar WHERE anahtar='ekstra_aylar'").fetchone()
        if not satir or not satir[0]:
            return set()
        sonuc = set()
        for tok in satir[0].split(","):
            y, _, a = tok.strip().partition("-")
            if y.isdigit() and a.isdigit():
                sonuc.add((int(y), int(a)))
        return sonuc

    def _ekstra_ay_kaydet(self, yil, ay):
        aylar = self._ekstra_aylari_yukle()
        aylar.add((yil, ay))
        deger = ",".join(f"{y}-{a}" for y, a in sorted(aylar))
        self.db.execute("INSERT OR REPLACE INTO ayarlar (anahtar, deger) "
                        "VALUES ('ekstra_aylar', ?)", (deger,))
        self.db.commit()

    def _ay_gorunur_hesapla(self, yil):
        """Seçili yıl için gösterilecek ay numaralarını (1-12) hesaplar:
        geçmiş bir yılda 12 ay da 'gerçekleşmiş' sayılır; içinde
        bulunduğumuz yılda yalnızca bugünün ayından yıl sonuna kadar olanlar
        (kullanıcı uygulamayı hangi ayda kurduysa oradan itibaren, geçmiş
        ayları önden boş boş göstermeden); gelecekteki bir yılda (kullanıcı
        '+' ile eklediyse) hiçbiri varsayılan değildir. Bunlara veri bulunan
        aylar ve '+' ile elle açılan aylar eklenir — kayıt/ekstra her zaman
        öncelikli, kısıtlama yalnızca "henüz kullanılmamış, boş" ayları
        gizlemek içindir."""
        bugun = date.today()
        if yil < bugun.year:
            varsayilan = set(range(1, 13))
        elif yil == bugun.year:
            varsayilan = set(range(bugun.month, 13))
        else:
            varsayilan = set()
        veri_aylari = {int(r[0]) for r in self.db.execute(
            "SELECT DISTINCT substr(tarih, 6, 2) FROM kayitlar "
            "WHERE substr(tarih, 1, 4) = ?", (str(yil),))}
        ekstra = {a for (y, a) in self._ekstra_aylari_yukle() if y == yil}
        return sorted(varsayilan | veri_aylari | ekstra)

    def _ay_bar_yenile(self):
        for w in self.ay_bar.winfo_children():
            w.pack_forget()
        self.ay_gorunur = self._ay_gorunur_hesapla(self.secili_yil)
        for a in self.ay_gorunur:
            self.ay_dugmeleri[a].pack(side="left")
        if len(self.ay_gorunur) < 12:  # gizli ay kaldıysa "+" göster
            self.ay_arti_dugme.pack(side="left", padx=(4, 0))
        self.ay_dugmeleri[0].pack(side="left", padx=(8, 0))  # Tüm Yıl

    def _ay_arti_dugmesi_olustur(self):
        self.ay_arti_dugme = self._sekme_dugmesi(self.ay_bar, "+", self._ay_arti_tiklandi)

    def _ay_arti_tiklandi(self):
        """Henüz açılmamış aylardan en yakınını (kronolojik sırayla) açar —
        yıl '+'ının ay karşılığı."""
        gizli = [a for a in range(1, 13) if a not in self.ay_gorunur]
        if not gizli:
            return
        yeni_ay = min(gizli)
        self._ekstra_ay_kaydet(self.secili_yil, yeni_ay)
        self._ay_bar_yenile()
        self._ay_sec(yeni_ay)

    def _ay_sag_tik(self, ay):
        """Yalnızca '+' ile elle açılmış, kaydı olmayan ay sekmeleri
        kaldırılabilir — yıl sekmelerindeki _yil_sag_tik ile aynı kural."""
        if (self.secili_yil, ay) not in self._ekstra_aylari_yukle():
            return
        sayi = self.db.execute(
            "SELECT COUNT(*) FROM kayitlar WHERE substr(tarih, 1, 4) = ? "
            "AND substr(tarih, 6, 2) = ?",
            (str(self.secili_yil), f"{ay:02d}")).fetchone()[0]
        if sayi:
            messagebox.showinfo(
                "Silinemez",
                f"{AYLAR[ay - 1]} {self.secili_yil} içinde kayıt bulunduğu "
                "için sekme kaldırılamaz.")
            return
        if not messagebox.askyesno(
                "Ay Sekmesini Sil",
                f"{AYLAR[ay - 1]} {self.secili_yil} sekmesi kaldırılsın mı?"):
            return
        ekstra = self._ekstra_aylari_yukle()
        ekstra.discard((self.secili_yil, ay))
        deger = ",".join(f"{y}-{a}" for y, a in sorted(ekstra))
        self.db.execute("INSERT OR REPLACE INTO ayarlar (anahtar, deger) "
                        "VALUES ('ekstra_aylar', ?)", (deger,))
        self.db.commit()
        self._ay_bar_yenile()
        if self.secili_ay == ay:
            self.secili_ay = max(self.ay_gorunur) if self.ay_gorunur else 0
            self._sekmeleri_boya()
            self.listele()

    def _varsayilan_tarih(self):
        bugun = date.today()
        # "Tüm Yıl" (0) seçiliyken: aynı yıldaysak bugün, değilse yılın 1 Ocak'ı
        ay = self.secili_ay or (bugun.month if self.secili_yil == bugun.year else 1)
        if (self.secili_yil, ay) == (bugun.year, bugun.month):
            return bugun
        return date(self.secili_yil, ay, 1)

    def _yil_sec(self, yil):
        self.secili_yil = yil
        self._ay_bar_yenile()
        # Bu yılda daha önce seçilmiş bir ay hatırlanıyorsa (bkz. _ay_sec)
        # ve hâlâ görünürse onu geri getir — kullanıcı örn. Temmuz'dayken
        # başka bir yıla uğrayıp geri dönünce Temmuz'da kalmalı, "Tüm Yıl"a
        # sıfırlanmamalı. Hatırlanan yoksa/artık görünmüyorsa eski kural
        # geçerli: en son görünür aya düş — hiçbir düğmenin vurgulanmadığı
        # belirsiz bir duruma düşülmesin.
        hatirlanan = self._yil_son_ay.get(yil)
        if hatirlanan is not None and (hatirlanan == 0 or hatirlanan in self.ay_gorunur):
            self.secili_ay = hatirlanan
        elif self.secili_ay != 0 and self.secili_ay not in self.ay_gorunur:
            self.secili_ay = max(self.ay_gorunur) if self.ay_gorunur else 0
        self._sekmeleri_boya()
        self.listele()
        self.yil_ozet_ciz()

    def _ay_sec(self, ay):
        self.secili_ay = ay
        self._yil_son_ay[self.secili_yil] = ay
        self._sekmeleri_boya()
        self.listele()

    def _yil_kaydir(self, yon):
        if self.secili_yil not in self.yil_sirasi:
            return
        idx = self.yil_sirasi.index(self.secili_yil) + yon
        if 0 <= idx < len(self.yil_sirasi):
            self._yil_sec(self.yil_sirasi[idx])

    def _yil_sag_tik(self, yil):
        if yil not in self._ekstra_yillari_yukle():
            return  # sadece "+" ile eklenen boş yıllar silinebilir
        sayi = self.db.execute(
            "SELECT COUNT(*) FROM kayitlar WHERE substr(tarih, 1, 4) = ?",
            (str(yil),)).fetchone()[0]
        if sayi:
            messagebox.showinfo(
                "Silinemez", f"{yil} yılında kayıt bulunduğu için sekme kaldırılamaz.")
            return
        if not messagebox.askyesno(
                "Yıl Sekmesini Sil", f"{yil} yılı sekmesi kaldırılsın mı?"):
            return
        konum = self.yil_sirasi.index(yil)
        self.yil_dugmeleri.pop(yil).destroy()
        self.yil_sirasi.pop(konum)
        ekstra = self._ekstra_yillari_yukle()
        ekstra.discard(yil)
        deger = ",".join(str(y) for y in sorted(ekstra))
        self.db.execute("INSERT OR REPLACE INTO ayarlar (anahtar, deger) "
                        "VALUES ('ekstra_yillar', ?)", (deger,))
        self.db.commit()
        if self.secili_yil == yil:
            if not self.yil_sirasi:  # hiç sekme kalmadıysa bu yılı geri getir
                self._yil_dugmesi_ekle(date.today().year)
            self._yil_sec(self.yil_sirasi[min(konum, len(self.yil_sirasi) - 1)])

    # ------------------------------------------------------------ Tema
    def _tema_degistir(self):
        self.tema = "acik" if self.tema == "koyu" else "koyu"
        self.db.execute("INSERT OR REPLACE INTO ayarlar (anahtar, deger) "
                        "VALUES ('tema', ?)", (self.tema,))
        self.db.commit()
        tema_uygula(self.tema)

        # Filtre durumunu koru, arayüzü yeni renklerle baştan kur
        eski_yil, eski_ay = self.secili_yil, self.secili_ay
        eski = (self.f_tur.get(), self.f_kategori.get(), self.f_ara.get())
        self._arayuzu_yeniden_kur()  # bugünün yıl/ayını seçip kuruluşu tamamlar
        if eski_yil in self.yil_sirasi:
            self.secili_yil = eski_yil
            self.secili_ay = eski_ay
            self._ay_bar_yenile()  # eski_yil bugünün yılından farklıysa görünür aylar da değişir
            self._sekmeleri_boya()
        self.yenile()
        self.f_tur.set(eski[0] or "Tümü")
        if eski[1] in self.f_kategori.cget("values"):
            self.f_kategori.set(eski[1])
        self.f_ara.insert(0, eski[2])
        self.listele()

    # ------------------------------------------------------------ Izgara hücreleri
    def _izg_tekerlek(self, event):
        """Yalnızca imleç ızgara alanının içindeyken kaydırır; diğer widget'ların
        kendi tekerlek davranışına karışmaz."""
        if not getattr(self, "izg_canvas", None) or not self.izg_canvas.winfo_exists():
            return
        w = event.widget
        while isinstance(w, tk.Misc):
            if w is self.izg_canvas:
                self.izg_canvas.yview_scroll(int(-event.delta / 120), "units")
                return
            w = w.master

    @staticmethod
    def _hucre_metni_goster(c, deger):
        """Hücrede gösterilecek metin: açılır liste sütunlarında sağa ok konur."""
        alan = IZGARA_KOLONLAR[c - 1][0] if 1 <= c <= len(IZGARA_KOLONLAR) else None
        if alan in ACILIR_LISTE_ALANLARI and deger:
            return f"{deger}{ACILIR_OK}"
        return deger

    @staticmethod
    def _hucre_metni_al(c, gorunen):
        """Kopyalama/kaydetme için hücre metninden görsel oku söker."""
        alan = IZGARA_KOLONLAR[c - 1][0] if 1 <= c <= len(IZGARA_KOLONLAR) else None
        if alan in ACILIR_LISTE_ALANLARI and gorunen.endswith(ACILIR_OK):
            return gorunen[: -len(ACILIR_OK)].rstrip()
        return gorunen

    def _hucre(self, r, c, metin, bg, fg):
        # Her hücrede sabit 2px'lik bir çerçeve payı var; normalde hücrenin kendi
        # rengiyle boyandığı için görünmez, aktif hücrede maviye çevrilir. Kalınlık
        # sabit olduğundan seçim gezerken sütun genişlikleri oynamaz.
        lbl = tk.Label(self.izgara, text=metin, bg=bg, fg=fg,
                       font=FONT_B, anchor="center",
                       padx=4, pady=3, highlightthickness=2, highlightbackground=bg)
        lbl.grid(row=r, column=c, sticky="nsew", padx=(1, 0), pady=(1, 0))
        self.hucre[(r, c)] = lbl
        return lbl

    def _satir_rengi(self, r, tur):
        """Zebra deseni + tür rengi. Satır numarası O(1) sözlükten okunur;
        eskiden her hücre için liste taranıyordu ve ızgara kurulumu O(n²) idi."""
        no = self._satir_no.get(r, 1)
        bg = ZEBRA if no % 2 == 0 else SURFACE
        fg = GREEN if tur == "Gelir" else RED if tur == "Gider" else FG
        return bg, fg

    def _veri_satiri_yap(self, r, dbid, tur, degerler):
        self.satir_dbid[r] = dbid
        self.satir_tur[r] = tur
        self._veri_satir_sirasi.append(r)
        self._satir_no[r] = len(self._veri_satir_sirasi)
        bg, fg = self._satir_rengi(r, tur)
        no = self._hucre(r, 0, str(self._satir_no[r]), SURF2, MUTED)
        # Satır numarasına tıklama Excel'deki gibi TÜM satırı seçer;
        # Shift+tıklama son seçilen satırdan buraya kadar ARALIK seçer
        # (toplu silme/kopyalama için).
        no.bind("<Button-1>", lambda e, rr=r: self._aktif_hucre_ayarla(rr, 1, kip="satir"))
        no.bind("<Shift-Button-1>", lambda e, rr=r: self._satir_araligi_tikla(rr))
        no.bind("<Button-3>", lambda e, rr=r: self._sag_tik_menu_ac(e, rr))
        for c, deger in enumerate(degerler, start=1):
            cl = self._hucre(r, c, self._hucre_metni_goster(c, deger), bg, fg)
            # Tek tıklama hücreyi seçer, çift tıklama düzenlemeye açar (Excel)
            cl.bind("<Button-1>", lambda e, rr=r, cc=c: self._hucre_sec_tikla(rr, cc))
            if IZGARA_KOLONLAR[c - 1][0] == "tarih":
                # Tarih hücresine çift tıklamak günün tarihini girer
                cl.bind("<Double-Button-1>", lambda e, rr=r, cc=c: self._tarih_cift_tikla(rr, cc))
            else:
                cl.bind("<Double-Button-1>", lambda e, rr=r, cc=c: self._hucre_tikla(rr, cc))
            cl.bind("<Button-3>", lambda e, rr=r: self._sag_tik_menu_ac(e, rr))

    def _satir_bicimle(self, r, tur, degerler):
        _, fg = self._satir_rengi(r, tur)
        for c, d in enumerate(degerler, start=1):
            w = self.hucre.get((r, c))
            if w:
                w.config(text=self._hucre_metni_goster(c, d), fg=fg)
        self.satir_tur[r] = tur

    def _satir_no_yenile(self):
        for i, r in enumerate(self._veri_satir_sirasi, start=1):
            self._satir_no[r] = i
            w = self.hucre.get((r, 0))
            if w:
                w.config(text="!" if r in self._gecersiz_satirlar else str(i))

    def _satir_no_boya(self, r):
        """Satır numarası hücresinin rengi: seçili > kaydedilmedi > normal."""
        w = self.hucre.get((r, 0))
        if not w or not w.winfo_exists():
            return
        if r == self._secili_satir:
            renk, yazi = BLUE, BTN_FG
        elif r in self._gecersiz_satirlar:
            renk, yazi = RED, BTN_FG
        else:
            renk, yazi = SURF2, MUTED
        w.config(bg=renk, fg=yazi, highlightbackground=renk)

    def _satir_sec(self, r):
        eski, self._secili_satir = self._secili_satir, r
        if eski is not None and eski != r:
            self._satir_no_boya(eski)
        self._satir_no_boya(r)

    def _sutun_vurgu(self, c, acik):
        w = self.hucre.get((0, c))
        if w:
            renk = BLUE if acik else SURF2
            w.config(bg=renk, fg=BTN_FG if acik else FG, highlightbackground=renk)

    # ------------------------------------------------------------ Aktif hücre (Excel tarzı)
    def _hucre_varsayilan_bg(self, r, c):
        """Vurgu kaldırılınca hücrenin dönmesi gereken arka plan."""
        if r == 0 or c == 0:
            return SURF2
        if r not in self._satir_no:
            return SURFACE
        return self._satir_rengi(r, self.satir_tur.get(r))[0]

    def _vurgu_temizle(self):
        """Önceki seçim bandını ve aktif hücre çerçevesini eski haline döndürür.
        Yalnızca gerçekten boyanmış hücrelere dokunur — her tuşta tüm ızgarayı
        yeniden boyamak ok tuşuyla hızlı gezinmede takılmaya yol açıyordu."""
        for rc in self._vurgulu_hucreler:
            w = self.hucre.get(rc)
            if w:
                bg = self._hucre_varsayilan_bg(*rc)
                w.config(bg=bg, highlightbackground=bg)
        self._vurgulu_hucreler.clear()
        if self._secili_sutun is not None:
            self._sutun_vurgu(self._secili_sutun, False)
            self._secili_sutun = None

    def _satir_eksik_mi(self, r):
        """Satırda en az bir alan dolu, en az bir alan boşsa (yarım kalmış
        giriş) True döner. Tamamen boş (hiç dokunulmamış) ya da tamamen dolu
        satırlar için False — ikisi de normal durumlardır, uyarı gerektirmez."""
        if r not in self.satir_dbid:
            return False
        dolu = [bool(d) for d in self._satir_degerleri(r)]
        return any(dolu) and not all(dolu)

    def _grid_uyarisi(self, baslik, mesaj, tur="warning"):
        """messagebox.showwarning/showerror ile aynı, ama modal kapanınca ana
        pencereye ve ızgaraya odağı AÇIKÇA geri verir. Windows'ta yerel mesaj
        kutusu kapandıktan sonra ana pencere klavye/fare odağını düzgün geri
        almayabiliyor — gerçek kullanıcı raporu: uyarıyı kapattıktan sonra
        ilk birkaç tıklama hücreye ulaşmıyor, yalnızca pencereyi öne
        getiriyor ('kilitlenmiş gibi' hissettiriyor). TakvimPopup'ta zaten
        aynı desen (lift + focus_set) kullanılıyordu, burada da uyguluyoruz."""
        gosterici = {"error": messagebox.showerror, "info": messagebox.showinfo}
        gosterici.get(tur, messagebox.showwarning)(baslik, mesaj)
        self.lift()
        self.focus_force()
        if self.izg_canvas.winfo_exists():
            self.izg_canvas.focus_set()

    def _eksik_satirlari_uyar(self):
        """Pencere kapanırken yarım bırakılmış (bazı alanları dolu, bazıları
        boş) satırlar varsa tek bir özet pencereyle uyarır. Böyle satırlar
        veritabanına hiç yazılmadığından kapanışla birlikte kaybolur —
        kullanıcı satır satır dolaşırken değil, ancak asıl çıkışta uyarılır;
        aksi halde ör. önce tüm satırların yalnızca tarihini girmek isteyen
        kullanıcı her satır değiştirişinde gereksiz bir uyarı görürdü."""
        etiketler = ("Tarih", "Tür", "Kategori", "Açıklama", "Tutar")
        satirlar = []
        for r in self._veri_satir_sirasi:
            if not self._satir_eksik_mi(r):
                continue
            eksikler = [ad for ad, deger in zip(etiketler, self._satir_degerleri(r))
                       if not deger]
            no = self._satir_no.get(r)
            if no is not None and eksikler:
                satirlar.append(f"Satır {no}: {', '.join(eksikler)}")
        if not satirlar:
            return
        self._grid_uyarisi(
            "Eksik Alan",
            "Şu satırlar yarım bırakıldığı için kaydedilmeyecek:\n\n"
            + "\n".join(satirlar) +
            "\n\nYine de çıkabilir ya da geri dönüp tamamlayabilirsiniz.")

    def _aktif_hucre_ayarla(self, r, c, kip="hucre", gorunur=True):
        """Aktif hücreyi taşır: mavi çerçeve, satır numarası ve sütun başlığı
        vurgusu, satır/sütun kipinde ilgili bandın tonlanması."""
        if r not in self.satir_dbid or not (1 <= c <= len(IZGARA_KOLONLAR)):
            return
        self._vurgu_temizle()
        self._aktif_hucre = (r, c)
        self._secim_kipi = kip

        if kip == "satir":
            # Bu satır, olası bir sonraki Shift+Click aralığının çapası olur
            self._satir_araligi_capa = r
            bant = [(r, cc) for cc in range(1, len(IZGARA_KOLONLAR) + 1)]
        elif kip == "satir_araligi":
            bant = [(rr, cc) for rr in self._secili_araligi_satirlari
                    for cc in range(1, len(IZGARA_KOLONLAR) + 1)]
        elif kip == "sutun":
            bant = [(rr, c) for rr in self._veri_satir_sirasi]
        elif kip == "hepsi":
            bant = [(rr, cc) for rr in self._veri_satir_sirasi
                    for cc in range(1, len(IZGARA_KOLONLAR) + 1)
                    if self.satir_dbid.get(rr) is not None]
        else:
            bant = []
        for rc in bant:
            w = self.hucre.get(rc)
            if w:
                w.config(bg=SECIM, highlightbackground=SECIM)
                self._vurgulu_hucreler.add(rc)

        aktif = self.hucre.get((r, c))
        if aktif:
            aktif.config(highlightbackground=BLUE)
            self._vurgulu_hucreler.add((r, c))

        self._satir_sec(r)
        self._secili_sutun = c
        self._sutun_vurgu(c, True)
        if gorunur:
            self._hucreyi_gorunur_yap(r)
        self._durumu_guncelle()  # gerekçe, üzerinde durulan satıra göre değişir
        self.izg_canvas.focus_set()

    def _hucreyi_gorunur_yap(self, r):
        """Klavyeyle gezinirken aktif satırı kaydırma alanının içine getirir."""
        w = self.hucre.get((r, 1))
        if not w or not w.winfo_exists():
            return
        self.izgara.update_idletasks()
        ust, yukseklik = w.winfo_y(), w.winfo_height()
        alt = ust + yukseklik
        toplam = max(1, self.izgara.winfo_height())
        gorunen = self.izg_canvas.winfo_height()
        y0 = self.izg_canvas.canvasy(0)
        if ust < y0:
            self.izg_canvas.yview_moveto(ust / toplam)
        elif alt > y0 + gorunen:
            self.izg_canvas.yview_moveto(max(0, alt - gorunen) / toplam)

    # ------------------------------------------------------------ Sütun genişliği sürükleme
    KOLON_KENAR_PX = 6

    def _kolon_kenar_mi(self, widget, event):
        return widget.winfo_width() - event.x <= self.KOLON_KENAR_PX

    def _kolon_kenar_hover(self, event, c):
        if self._resize_kolon is not None:
            return  # sürükleme sürüyor, imleci değiştirme
        event.widget.config(cursor="sb_h_double_arrow"
                            if self._kolon_kenar_mi(event.widget, event) else "")

    def _kolon_resize_basla(self, event, c):
        self._resize_kolon = None
        if self._kolon_kenar_mi(event.widget, event):
            self._resize_kolon = c
            self._resize_x0 = event.x_root
            self._resize_w0 = self._kolon_genislikleri[c]

    def _kolon_resize_suruklet(self, event, c):
        if self._resize_kolon != c:
            return
        yeni = max(30, self._resize_w0 + (event.x_root - self._resize_x0))
        self._kolon_genislikleri[c] = yeni
        self.izgara.grid_columnconfigure(c, minsize=yeni)
        self.bakiye_bar.grid_columnconfigure(c, minsize=yeni)  # sabit çubukla hizalı kalsın

    def _kolon_resize_birak(self, event, c):
        if self._resize_kolon != c:
            return
        self._resize_kolon = None
        self._kolon_genislikleri_kaydet()

    # ------------------------------------------------------------ Klavye (Excel tuş haritası)
    def _satir_indeksi(self, r):
        no = self._satir_no.get(r)
        return None if no is None else no - 1

    def _satir_araligi_tikla(self, r):
        """Satır numarasına Shift+Click: son düz tıklanan satırdan (çapa)
        bu satıra kadar olan TÜM satırları tek bir bant olarak seçer —
        Excel'deki Shift+Click aralık seçimiyle aynı davranış. Toplu silme
        (Delete) ve toplu kopyalama (Ctrl+C) bu seçimi kullanabilir."""
        if r not in self.satir_dbid:
            return
        capa = self._satir_araligi_capa
        if capa is None or capa not in self.satir_dbid:
            capa = r  # henüz düz bir satır tıklaması olmadıysa tek satır seç
        i1, i2 = self._satir_indeksi(capa), self._satir_indeksi(r)
        if i1 is None or i2 is None:
            return
        bas, bit = min(i1, i2), max(i1, i2)
        self._secili_araligi_satirlari = self._veri_satir_sirasi[bas:bit + 1]
        self._aktif_hucre_ayarla(r, 1, kip="satir_araligi")

    def _hucre_tasi(self, dr, dc, sar=False):
        """Aktif hücreyi taşır. sar=True (Tab) satır sonunda alt satırın başına
        geçer; ok tuşlarında kenarda durulur."""
        if self._aktif_hucre is None:
            return
        r, c = self._aktif_hucre
        i = self._satir_indeksi(r)
        if i is None:
            return
        son_c = len(IZGARA_KOLONLAR)
        nc, ni = c + dc, i + dr
        if sar:
            if nc > son_c:
                nc, ni = 1, ni + 1
            elif nc < 1:
                nc, ni = son_c, ni - 1
        nc = min(max(nc, 1), son_c)
        ni = min(max(ni, 0), len(self._veri_satir_sirasi) - 1)
        yeni_r = self._veri_satir_sirasi[ni]
        self._aktif_hucre_ayarla(yeni_r, nc)
        self._acilir_hucreye_gecince_ac(yeni_r, nc)

    def _sayfa_satiri(self):
        """PageUp/PageDown için bir ekrana sığan satır sayısı."""
        ornek = self.hucre.get((self._veri_satir_sirasi[0], 1)) if self._veri_satir_sirasi else None
        h = ornek.winfo_height() if ornek and ornek.winfo_exists() else 30
        return max(1, self.izg_canvas.winfo_height() // max(1, h))

    def _izgara_tus(self, event):
        """Izgara odaktayken (editör kapalı) tuşları Excel gibi yorumlar."""
        if self._aktif_ed or self._aktif_hucre is None:
            return None
        r, c = self._aktif_hucre
        ks = event.keysym
        shift = bool(event.state & 0x0001)
        ctrl = bool(event.state & 0x0004)
        son_c = len(IZGARA_KOLONLAR)
        satirlar = self._veri_satir_sirasi

        if ks == "Up":
            self._hucre_tasi(-1, 0)
        elif ks == "Down":
            self._hucre_tasi(1, 0)
        elif ks == "Left":
            self._hucre_tasi(0, -1)
        elif ks == "Right":
            self._hucre_tasi(0, 1)
        elif ks in ("Tab", "ISO_Left_Tab"):
            self._hucre_tasi(0, -1 if (shift or ks == "ISO_Left_Tab") else 1, sar=True)
        elif ks == "Return":
            self._hucre_tasi(-1 if shift else 1, 0)
        elif ks == "Home":
            self._aktif_hucre_ayarla(satirlar[0] if ctrl else r, 1)
        elif ks == "End":
            self._aktif_hucre_ayarla(satirlar[-1] if ctrl else r, son_c)
        elif ks == "Prior":
            self._hucre_tasi(-self._sayfa_satiri(), 0)
        elif ks == "Next":
            self._hucre_tasi(self._sayfa_satiri(), 0)
        elif ks == "F2":
            self._hucre_ac(r, c)
        elif ctrl and ks in ("a", "A"):
            self._hepsini_sec()
        elif ks in ("Delete", "BackSpace"):
            self._secimi_temizle()
        elif event.char and event.char.isprintable() and not ctrl:
            self._hucre_ac(r, c, baslangic=event.char)
        else:
            return None
        return "break"

    def _hucre_sec_tikla(self, r, c):
        """Tek tıklama: açık düzenleyiciyi kapatıp hücreyi seçer."""
        self._editoru_bitir()
        self._aktif_hucre_ayarla(r, c)
        self._acilir_hucreye_gecince_ac(r, c)

    def _hucre_tikla(self, r, c):
        self._hucre_ac(r, c)

    def _tarih_cift_tikla(self, r, c):
        """Tarih hücresine çift tıklamak, var olan değere bakmaksızın günün
        (bugünün) tarihini girer — hızlı 'bugün' kısayolu. _varsayilan_tarih
        KASITLI OLARAK kullanılmıyor: o, seçili yıl/ay sekmesine göre değişir
        (örn. geçmiş bir ay sekmesindeyken ayın 1'ini döner), burada istenen
        her zaman gerçek bugünün tarihi."""
        self._hucre_ac(r, c)
        ed = self._aktif_ed
        if ed is None or ed["alan"] != "tarih":
            return
        w = ed["widget"]
        w.delete(0, "end")
        w.insert(0, date.today().strftime("%d.%m.%Y"))
        w.select_range(0, "end")
        w.icursor("end")

    def _acilir_hucreye_gecince_ac(self, r, c):
        """Tür/Kategori hücresine gelindiği an (ok tuşu, Tab ya da tek
        tıklama ile) açılır listeyi otomatik etkinleştirir — kullanıcı ayrıca
        F2/çift tıklama yapmak zorunda kalmasın. Native açılır kutuyu da
        (popdown) mümkünse doğrudan açar; desteklenmiyorsa editör yine de
        klavyeye hazır (harf/ok tuşuyla seçime) açık kalır."""
        alan = IZGARA_KOLONLAR[c - 1][0] if 1 <= c <= len(IZGARA_KOLONLAR) else None
        if alan not in ACILIR_LISTE_ALANLARI or r not in self.satir_dbid:
            return
        self._hucre_ac(r, c)
        ed = self._aktif_ed
        if ed is not None:
            try:
                ed["widget"].tk.call("ttk::combobox::Post", str(ed["widget"]))
            except tk.TclError:
                pass  # popdown zorlanamadıysa editör yine de açık kalır

    def _baslik_tikla(self, event, c):
        """Sütun başlığı: kenardaysa genişlik sürükleme, değilse sütun seçimi."""
        self._kolon_resize_basla(event, c)
        if self._resize_kolon is None and self._veri_satir_sirasi:
            self._editoru_bitir()
            self._aktif_hucre_ayarla(self._veri_satir_sirasi[0], c, kip="sutun")

    def _baslik_cift_tikla(self, event, c):
        """Başlık çift tıklama: kenardaysa sütun genişliğini otomatik
        ayarlar (eski davranış); Tutar başlığındaysa tutara göre sıralar."""
        if self._kolon_kenar_mi(event.widget, event):
            self._kolon_otomatik_genislet(event, c)
        elif IZGARA_KOLONLAR[c - 1][0] == "tutar":
            self._tutar_sirasini_degistir()

    def _tutar_sirasini_degistir(self):
        """Tutar başlığına her çift tıklama azalan/artan sıralama arasında
        geçiş yapar: ilk tıklamada en yüksekten en düşüğe, sonrakinde
        tersi. Varsayılan (tarih) sıraya dönmek için Sıra başlığına
        tıklanır — bkz. _sira_basligina_tikla."""
        self._siralama = ("tutar_artan" if self._siralama == "tutar_azalan"
                          else "tutar_azalan")
        self._editoru_bitir()
        self.listele()

    def _sira_basligina_tikla(self):
        """Sıra başlığına tıklamak, Tutar'a göre sıralamayı bırakıp
        varsayılan (tarih) sıraya döner."""
        if self._siralama == "varsayilan":
            return
        self._siralama = "varsayilan"
        self._editoru_bitir()
        self.listele()

    def _kolon_otomatik_genislet(self, event, c):
        """Başlık kenarına çift tıklama: sütunu en uzun içeriğe göre genişletir."""
        if not self._kolon_kenar_mi(event.widget, event):
            return
        olcer = tkfont.Font(font=FONT)
        olcer_b = tkfont.Font(font=FONT_B)
        en = olcer_b.measure(IZGARA_KOLONLAR[c - 1][1])
        for r in self._veri_satir_sirasi:
            w = self.hucre.get((r, c))
            if w:
                en = max(en, olcer.measure(w.cget("text")))
        yeni = max(IZGARA_KOLONLAR[c - 1][2], en + 24)  # kenar boşluğu payı
        self._kolon_genislikleri[c] = yeni
        self.izgara.grid_columnconfigure(c, minsize=yeni)
        self.bakiye_bar.grid_columnconfigure(c, minsize=yeni)
        self._kolon_genislikleri_kaydet()

    # ------------------------------------------------------------ Temizleme / pano / geri alma
    def _hepsini_sec(self):
        """Ctrl+A: geçerli filtredeki tüm veri satırlarını band olarak seçer.
        Aktif hücre değişmez; Delete tüm kayıtları siler (onay ile)."""
        if self._aktif_hucre is None and self._veri_satir_sirasi:
            self._aktif_hucre = (self._veri_satir_sirasi[0], 1)
        if self._aktif_hucre is None:
            return
        r, c = self._aktif_hucre
        self._aktif_hucre_ayarla(r, c, kip="hepsi", gorunur=False)

    def _secimi_temizle(self):
        """Delete/BackSpace: hücre kipinde tek hücreyi, satır kipinde kaydı,
        sütun kipinde o sütunu tüm satırlarda, 'hepsi' kipinde tüm kayıtları
        siler (onay ile). Tümü Ctrl+Z ile geri alınır."""
        if self._aktif_hucre is None:
            return
        r, c = self._aktif_hucre
        if self._secim_kipi == "satir":
            self._kaydi_sil(r, sor=False)
            return
        if self._secim_kipi == "hepsi":
            self._secili_satirlari_sil(
                list(self._veri_satir_sirasi),
                "Tümünü Sil",
                "Listedeki {n} kayıt kalıcı olarak silinsin mi?\n"
                "(Ctrl+Z ile tek seferde geri alınabilir.)")
            return
        if self._secim_kipi == "satir_araligi":
            self._secili_satirlari_sil(
                list(self._secili_araligi_satirlari),
                "Seçili Kayıtları Sil",
                "Seçili {n} kayıt kalıcı olarak silinsin mi?\n"
                "(Ctrl+Z ile tek seferde geri alınabilir.)")
            return
        hedefler = ([(rr, c) for rr in list(self._veri_satir_sirasi)]
                    if self._secim_kipi == "sutun" else [(r, c)])
        self._geri_al_grup_basla()
        hata_olustu = False
        # _satiri_kaydet artık toplu işlem sırasında (bkz. _toplu_yazim) bir
        # satır filtre dışına düşse bile döngü İÇİNDE yenile() ÇAĞIRMIYOR —
        # pozisyon tabanlı indeksleri bozmamak için (bkz. _hucre_yapistir'deki
        # aynı düzeltme, kanıtlanmış bir veri bozulması hatasıydı). Bunun
        # yerine kaç satırın filtre dışına düştüğünü sayıp döngü bitince
        # BURADA tazeliyoruz — koşulsuz yenile() çağırmak, tek hücre
        # temizlemede henüz kaydedilmemiş (geçersiz) bir satırın EKRANDA
        # temiz görünmesi gereken durumunu DB'deki eski haliyle geri
        # getirip bozardı (kanıtlandı, regresyon testiyle yakalandı).
        self._toplu_gorunmez_sayisi = 0
        try:
            with self._toplu_islem():
                temizlendi = False
                for rr, cc in hedefler:
                    w = self.hucre.get((rr, cc))
                    if w and w.cget("text"):
                        w.config(text="")
                        temizlendi = True
                        self._satiri_kaydet(rr)
                # Temizlik satırı geçersiz bıraktıysa veritabanı değişmez ve gruba
                # hiçbir işlem yazılmaz; boş grup da yığına girmediğinden Ctrl+Z bir
                # önceki ALAKASIZ işlemi geri alıyordu. Görüntü-tazeleme adımı koy:
                # _geri_al bu türe dokunmaz, sonundaki yenile() hücreyi veritabanındaki
                # haliyle geri getirir.
                if temizlendi and not self._geri_al_grup:
                    self._geri_al_kaydet(("goruntu", None, None, None))
        except Exception:
            hata_olustu = True
            self._geri_al_grup = None
            _hata_logla(*sys.exc_info(), " (toplu temizleme)")
            self._yenile_guvenli()
            messagebox.showerror(
                "İşlem Başarısız",
                "Temizleme sırasında beklenmeyen bir hata oluştu; hiçbir "
                "satır değiştirilmedi, veritabanı önceki hâlinde korundu.\n\n"
                f"Ayrıntı %APPDATA%\\Cuzdan\\hata.log dosyasına kaydedildi.\n"
                f"Teknik ayrıntı: {_exc_ozet(*sys.exc_info()[:2])}")
        finally:
            if not hata_olustu:
                self._geri_al_grup_bitir()
        gorunmez_sayisi = getattr(self, "_toplu_gorunmez_sayisi", 0)
        if hasattr(self, "_toplu_gorunmez_sayisi"):
            del self._toplu_gorunmez_sayisi
        # Yalnızca GERÇEKTEN bir satır filtre dışına düştüyse tazele — aksi
        # halde bu, henüz kaydedilmemiş (geçersiz) bir hücre temizliğinin
        # ekrandaki halini DB'deki eski değerle geri getirip bozardı.
        if not hata_olustu and gorunmez_sayisi:
            self.yenile()

    def _secili_satirlari_sil(self, satirlar, baslik, onay_metni):
        """Verilen satır token listesindeki kayıtları TEK bir toplu işlemde
        (ya hepsi ya hiçbiri) siler; onay ister, Ctrl+Z ile tek adımda geri
        alınabilir. Ctrl+A+Delete (tüm liste) ve Shift+Click satır aralığı
        toplu silmesi bunu paylaşır.

        onay_metni {n} yer tutucusu içermeli — silinecek kayıt sayısıyla
        doldurulur."""
        idler = [self.satir_dbid[r] for r in satirlar
                 if self.satir_dbid.get(r) is not None]
        if not idler:
            return
        if not messagebox.askyesno(baslik, onay_metni.format(n=len(idler))):
            return
        self._geri_al_grup_basla()
        hata_olustu = False
        try:
            with self._toplu_islem():
                for dbid in idler:
                    eski = self.db.execute(
                        "SELECT tarih, tur, kategori, aciklama, tutar FROM kayitlar "
                        "WHERE id=?", (dbid,)).fetchone()
                    if eski:
                        self.db.execute("DELETE FROM kayitlar WHERE id=?", (dbid,))
                        self._geri_al_kaydet(("sil", dbid, eski, None))
        except Exception:
            hata_olustu = True
            self._geri_al_grup = None
            _hata_logla(*sys.exc_info(), " (toplu silme)")
            self._yenile_guvenli()
            self._grid_uyarisi(
                "Silinemedi",
                "Kayıtlar silinirken beklenmeyen bir hata oluştu; hiçbir "
                "kayıt silinmedi, veritabanı önceki hâlinde korundu.\n\n"
                f"Ayrıntı %APPDATA%\\Cuzdan\\hata.log dosyasına kaydedildi.\n"
                f"Teknik ayrıntı: {_exc_ozet(*sys.exc_info()[:2])}",
                tur="error")
        finally:
            if not hata_olustu:
                self._geri_al_grup_bitir()
        if not hata_olustu:
            self.yenile()

    def _hucre_kopyala(self, event=None):
        """Ctrl+C: hücre kipinde aktif hücreyi; satır/sütun/hepsi kipinde tüm
        seçili bandı Excel'in anlayacağı biçimde (sekme + satır sonu) kopyalar.
        Kopyalanan biçim _hucre_yapistir'in beklediğiyle aynıdır — ızgaradan
        ızgaraya gidiş-dönüş çalışır."""
        if self._aktif_hucre is None:
            return None
        r, c = self._aktif_hucre
        son_c = len(IZGARA_KOLONLAR)
        if self._secim_kipi == "satir":
            satirlar, sutunlar = [r], range(1, son_c + 1)
        elif self._secim_kipi == "satir_araligi":
            satirlar, sutunlar = self._secili_araligi_satirlari, range(1, son_c + 1)
        elif self._secim_kipi == "sutun":
            satirlar, sutunlar = self._veri_satir_sirasi, [c]
        elif self._secim_kipi == "hepsi":
            satirlar, sutunlar = self._veri_satir_sirasi, range(1, son_c + 1)
        else:
            satirlar, sutunlar = [r], [c]
        parcalar = []
        for rr in satirlar:
            hucreler = [self._hucre_metni_al(cc, self.hucre[(rr, cc)].cget("text"))
                        for cc in sutunlar]
            # Izgaranın sonundaki boş dolgu satırları panoya taşınmasın
            if len(satirlar) > 1 and not any(h.strip() for h in hucreler):
                continue
            parcalar.append("\t".join(hucreler))
        self.clipboard_clear()
        self.clipboard_append("\r\n".join(parcalar))
        return "break"

    def _hucre_yapistir(self, event=None):
        """Excel'den gelen N×M bloğu aktif hücreden başlayıp yerleştirir.

        - Satır ayırıcı: satır sonu (\\r\\n veya \\n).
        - Sütun ayırıcı: sekme (Excel varsayılan). Sekme yoksa tek sütundur.
        - Aktif hücrenin altında yeterli boş satır yoksa gerektiği kadar yenisi
          eklenir; blok ızgara sağına taşarsa fazlalık atılır.
        - Her satır ayrı kaydedilir ama tümü tek geri alma grubudur (Ctrl+Z
          bir kerede geri alır).
        - Tutar sütununa "1.500" gibi bir değer geldiğinde tutar_coz'dan geçer.
        """
        if self._aktif_hucre is None:
            return "break"
        try:
            pano = self.clipboard_get()
        except tk.TclError:
            return "break"
        if not pano:
            return "break"

        # Excel panoya tab ayraçlı yazar; çok satırlı bir hücre (Alt+Enter ile
        # girilmiş) çift tırnak içine alınır ve içindeki satır sonları
        # TIRNAĞIN İÇİNDE kalır — elle splitlines()/split("\t") bunu görmeden
        # ayrı ızgara satırlarına bölerdi. csv.reader tırnak-duyarlı ayrıştırır.
        # io.StringIO ŞART: hazır bir satır listesi (ör. splitlines() çıktısı)
        # verilirse tırnak içindeki satır sonları sessizce kaybolur.
        try:
            blok = list(csv.reader(io.StringIO(pano), delimiter="\t"))
        except csv.Error:
            return "break"
        while blok and not any((h or "").strip() for h in blok[-1]):
            blok.pop()
        if not blok:
            return "break"
        # Izgara sanallaştırma kullanmıyor: her satır gerçek Tk widget'ları
        # (bkz. GORUNTULENECEK_SATIR_UST_SINIRI). Çok büyük bir bloğu
        # SESSİZCE kırpmak veri kaybı olurdu (paste'te satır atmak, salt
        # görüntüleme sınırlamaktan çok daha kötü) — bunun yerine kullanıcıyı
        # uyarıp onay istiyoruz; o isterse yine de devam edebilir.
        if len(blok) > self.GORUNTULENECEK_SATIR_UST_SINIRI:
            if not messagebox.askyesno(
                    "Büyük Yapıştırma",
                    f"Panoda {len(blok)} satır var. Bu kadar büyük bir bloğu "
                    "yapıştırmak uygulamayı bir süreliğine yanıtsız "
                    "bırakabilir.\n\nYine de devam edilsin mi?"):
                return "break"
        r0, c0 = self._aktif_hucre
        son_c = len(IZGARA_KOLONLAR)

        # Aktif hücrenin altında yeterli boş satır yoksa yenisi eklensin
        baslangic = self._satir_indeksi(r0) or 0
        gerekli = baslangic + len(blok)
        while len(self._veri_satir_sirasi) < gerekli:
            self._veri_satiri_yap(self._sonraki_r, None, None, ["", "", "", "", ""])
            self._sonraki_r += 1
        self._satir_no_yenile()

        self._geri_al_grup_basla()
        hata_olustu = False
        # Toplu yapıştırmada tarih-kaynaklı reddedilen satırların ızgara satır
        # numaralarını toplar; döngü bitince TEK bir özet uyarı penceresinde
        # gösterilir (bkz. _satiri_kaydet) — her satır için ayrı modal pencere
        # arayüzü kilitlerdi.
        self._toplu_tarih_uyarilari = []
        # Aynı nedenle: geçerli ay/filtre dışına düşüp listeden kalkan satır
        # sayısını sayar; _satiri_kaydet döngü İÇİNDE yenile() çağırmaz
        # (pozisyon tabanlı indeksleri bozardı — kanıtlandı), bunun yerine
        # döngü bitince BURADA tek seferlik yenile() + özet yapılır.
        self._toplu_gorunmez_sayisi = 0
        try:
            with self._toplu_islem():
                for dr, satir in enumerate(blok):
                    r = self._veri_satir_sirasi[baslangic + dr]
                    atilanlar = []
                    for dc, ham in enumerate(satir):
                        c = c0 + dc
                        if c > son_c:
                            break
                        deger = self._yapistir_hucre_degeri(r, c, ham)
                        if deger is None:
                            atilanlar.append(IZGARA_KOLONLAR[c - 1][1])
                            continue
                        w = self.hucre.get((r, c))
                        if w:
                            w.config(text=self._hucre_metni_goster(c, deger))
                    self._satiri_kaydet(r)
                    # Yeni satır + kaydetme sonrası hâlâ dbid yoksa satır eksik ya
                    # da geçersiz demektir. Kullanıcı bloğu bilinçli yapıştırdı,
                    # işareti "bekliyor" bırakmayıp hemen bildirelim.
                    if self.satir_dbid.get(r) is None:
                        gerekce = ("Kaydedilmedi — atlanan hücreler: "
                                   + ", ".join(atilanlar)) if atilanlar else \
                                  "Kaydedilmedi — satır eksik ya da geçersiz."
                        self._satir_gecersiz(r, gerekce)
                # Hiçbir satır kaydedilemediyse (tümü yeni ve eksik/geçersiz) grup
                # boş kalır ve yığına girmezdi; Ctrl+Z'nin yapıştırılan metni
                # ekrandan geri alabilmesi için görüntü-tazeleme adımı koy
                # (bkz. _satir_gecersiz ve _secimi_temizle).
                if not self._geri_al_grup:
                    self._geri_al_kaydet(("goruntu", None, None, None))
        except Exception:
            # _toplu_islem tüm bloğu rollback etti: DB yapıştırmadan önceki
            # hâlinde. Bu turda toplanan geri-al grubu artık geçersiz
            # (rollback edilen işlemlere işaret ediyor) — yığına girmesin.
            hata_olustu = True
            self._geri_al_grup = None
            _hata_logla(*sys.exc_info(), " (yapıştırma)")
            self._yenile_guvenli()  # ekranı DB'yle (rollback sonrası hâliyle) eşitle
            messagebox.showerror(
                "Yapıştırma Başarısız",
                "Yapıştırma sırasında beklenmeyen bir hata oluştu; hiçbir "
                "satır kaydedilmedi, veritabanı yapıştırmadan önceki "
                "hâlinde korundu.\n\n"
                f"Ayrıntı %APPDATA%\\Cuzdan\\hata.log dosyasına kaydedildi.\n"
                f"Teknik ayrıntı: {_exc_ozet(*sys.exc_info()[:2])}")
        finally:
            if not hata_olustu:
                self._geri_al_grup_bitir()
        tarih_uyarilari, self._toplu_tarih_uyarilari = self._toplu_tarih_uyarilari, None
        gorunmez_sayisi = getattr(self, "_toplu_gorunmez_sayisi", 0)
        if hasattr(self, "_toplu_gorunmez_sayisi"):
            del self._toplu_gorunmez_sayisi
        if not hata_olustu:
            # _satiri_kaydet döngü içinde yenile() çağırmadı (pozisyon
            # indekslerini bozmamak için) — en az bir satır listeden kalktıysa
            # ekranı burada, döngü tamamen bittikten sonra TEK seferde
            # tazeliyoruz.
            if gorunmez_sayisi:
                self.yenile()
            if tarih_uyarilari:
                metinler = [str(n) for n in tarih_uyarilari]
                numaralar = (metinler[0] if len(metinler) == 1 else
                            ", ".join(metinler[:-1]) + " ve " + metinler[-1])
                if len(metinler) == 1:
                    mesaj = f"{numaralar} numaralı kayıtta tarih bilgisi hatalı; bu satır kaydedilmedi."
                else:
                    mesaj = (f"{numaralar} numaralı kayıtlarda tarih bilgisi hatalı; "
                            "bu satırlar kaydedilmedi.")
                self._grid_uyarisi("Geçersiz Tarih", mesaj)
            if gorunmez_sayisi:
                mesaj = (f"{gorunmez_sayisi} kayıt geçerli ay/filtre dışına "
                        "kaydedildiği için listeden kalktı." if gorunmez_sayisi > 1 else
                        "1 kayıt geçerli ay/filtre dışına kaydedildiği için listeden kalktı.")
                self._grid_uyarisi("Kayıt Kaydedildi", mesaj, tur="info")
        return "break"

    def _yapistir_hucre_degeri(self, r, c, ham):
        """Panodan gelen tek hücreyi ilgili sütunun kabul edeceği biçime çevirir.
        Geçersizse None döner (o hücre atlanır)."""
        alan = IZGARA_KOLONLAR[c - 1][0]
        # csv.reader, tırnak içindeki çok satırlı bir hücrenin satır
        # sonlarını olduğu gibi (\r\n) korur — DB'de tek tip \n olsun.
        ham_normal = (ham or "").replace("\r\n", "\n").replace("\r", "\n")
        deger = self._turkce_duzelt(ham_normal.strip())
        if alan == "tutar":
            if not deger:
                return ""
            sayi = tutar_coz(deger)
            if sayi is None or sayi <= 0:
                return None
            # İşaretli bir tutar (ör. dışa aktarılmış bir Gider'in "-500,00"
            # gösterimi, S48) yalnızca satırın Tür'üyle TUTARLIYSA sessizce
            # pozitife çevrilir: tam satır yapıştırmada Tür aynı anda
            # geldiğinden burada güvenle çözülebilir (IZGARA_KOLONLAR'da tur
            # tutar'dan önce geldiğinden aynı satırda daha önce işlenmiş
            # olabilir). Tutarsızsa ya da Tür bilinmiyorsa (S15: yalnızca
            # Tutar'a dokunulup Tür'e dokunulmadıysa) reddedilir — hangi
            # tarafın yanlış olduğu belirsizdir, sessizce tahmin etmek yerine
            # satırı "kaydedilmedi" bırakmak yeğdir.
            if deger[:1] in ("+", "−", "-"):
                w = self.hucre.get((r, 2))
                satir_turu = self._hucre_metni_al(2, w.cget("text")).strip() if w else ""
                negatif_isaret = deger[:1] in ("−", "-")
                tutarli = (satir_turu == "Gider" and negatif_isaret) or \
                          (satir_turu == "Gelir" and not negatif_isaret)
                if not tutarli:
                    return None
            return para(sayi)
        if alan == "tur":
            return deger if deger in ("", "Gelir", "Gider") else None
        if alan == "tarih" and deger:
            # ISO tarihlerini (Excel'den kopyalayınca gelebilir) Türkçe biçime çevir
            try:
                return datetime.fromisoformat(deger).strftime("%d.%m.%Y")
            except ValueError:
                pass
        return deger

    @contextlib.contextmanager
    def _toplu_islem(self):
        """Birden çok satırı tek veritabanı işleminde kaydeder: ya hepsi ya
        hiçbiri. Blok içinde _satiri_kaydet ara-commit yapmaz; blok hatasız
        biterse tek seferde commit edilir, bir istisna çıkarsa tüm blok geri
        alınır (rollback) ve istisna yeniden fırlatılır — çağıran ekranı
        veritabanıyla tutarlı hale getirmek için yenile() çağırmalıdır.

        İç içe çağrılabilir (_satiri_kaydet artık tekil hücre commit'inde de
        bunu kullanıyor, paste/toplu temizleme de _satiri_kaydet'i kendi
        _toplu_islem'i içinde çağırıyor): yalnızca EN DIŞTAKİ çağrı işlem
        sınırının sahibidir ve commit/rollback yapar. İçteki çağrılar
        self._toplu_yazim zaten True olduğunu görüp sadece şeffafça devam
        eder — aksi halde iç çağrı erken commit edip dış işlemin
        atomikliğini bozardı."""
        if self._toplu_yazim:
            yield
            return
        self._toplu_yazim = True
        try:
            yield
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        finally:
            self._toplu_yazim = False

    def _yenile_guvenli(self):
        """Bir yazma hatası sonrası ekranı DB'yle eşitlemek için yenile()
        çağrılır — ama DB o anda HÂLÂ erişilemez durumdaysa (ör. başka bir
        bağlantı kilidi henüz bırakmadıysa) yenile()'nin kendisi de aynı
        istisnayı fırlatıp except bloğunun İÇİNDE yeni, yakalanmamış bir
        istisnaya yol açabiliyordu (kanıtlandı: gerçek bir sqlite3 kilidiyle
        tekrarlandı). Asıl hata zaten çağıran tarafından loglanıp kullanıcıya
        gösteriliyor; buradaki ikincil başarısızlık sessizce yutulmuyor,
        ayrıca loglanıyor ama ikinci bir diyalogla kullanıcıyı boğmuyor."""
        try:
            self.yenile()
        except Exception:
            _hata_logla(*sys.exc_info(), " (hata sonrası yenile)")

    def _geri_al_grup_basla(self):
        self._geri_al_grup = []

    def _geri_al_grup_bitir(self):
        grup, self._geri_al_grup = self._geri_al_grup, None
        if grup:
            self._geri_al_yigini.append(grup)
            del self._geri_al_yigini[:-GERI_AL_SINIRI]
            self._yinele_yigini.clear()  # yeni işlem yinele geçmişini geçersiz kılar

    def _geri_al_kaydet(self, islem):
        """islem = (tur, dbid, eski_veriler, yeni_veriler). Bir grup açıksa
        oraya, değilse tek adımlık kendi grubuna yazılır."""
        if self._geri_al_grup is not None:
            self._geri_al_grup.append(islem)
        else:
            self._geri_al_yigini.append([islem])
            del self._geri_al_yigini[:-GERI_AL_SINIRI]
            self._yinele_yigini.clear()  # yeni işlem yinele geçmişini geçersiz kılar

    def _gecmis_uygula(self, kaynak_yigin, hedef_yigin, ters):
        """_geri_al (Ctrl+Z) ve _yinele (Ctrl+Y) aynı grup-tersine çevirme
        mantığını ters yönlerde kullanıyordu; ortak gövde burada.

        ters=True  -> geri alma: grup TERS sırada işlenir, "eski" veriler uygulanır.
        ters=False -> yineleme:  grup İLERİ sırada işlenir, "yeni" veriler uygulanır.
        Her iki yönde de "ekle"/"sil" birbirinin ekleme/silme karşılığına döner."""
        if not kaynak_yigin:
            return "break"
        self._editoru_iptal()
        grup = kaynak_yigin.pop()
        sira = reversed(grup) if ters else grup
        for tur, dbid, eski, yeni in sira:
            if tur == "ekle":
                if ters:
                    self.db.execute("DELETE FROM kayitlar WHERE id=?", (dbid,))
                else:
                    self.db.execute("INSERT INTO kayitlar (id, tarih, tur, kategori, "
                                    "aciklama, tutar) VALUES (?, ?, ?, ?, ?, ?)",
                                    (dbid,) + tuple(yeni))
            elif tur == "guncelle":
                veri = eski if ters else yeni
                self.db.execute("UPDATE kayitlar SET tarih=?, tur=?, kategori=?, "
                                "aciklama=?, tutar=? WHERE id=?", tuple(veri) + (dbid,))
            elif tur == "sil":
                if ters:
                    self.db.execute("INSERT INTO kayitlar (id, tarih, tur, kategori, "
                                    "aciklama, tutar) VALUES (?, ?, ?, ?, ?, ?)",
                                    (dbid,) + tuple(eski))
                else:
                    self.db.execute("DELETE FROM kayitlar WHERE id=?", (dbid,))
            # "goruntu" (ve bilinmeyen türler): veritabanına dokunmaz, aşağıdaki
            # yenile() ekranı veritabanındaki haliyle tazeler (bkz. _secimi_temizle)
        self.db.commit()
        hedef_yigin.append(grup)
        del hedef_yigin[:-GERI_AL_SINIRI]
        self.yenile()
        return "break"

    def _geri_al(self, event=None):
        """Ctrl+Z: son kullanıcı işlemini (grup halinde) tersine çevirir ve
        grubu yinele yığınına taşır (Ctrl+Y ile geri getirilebilir)."""
        return self._gecmis_uygula(self._geri_al_yigini, self._yinele_yigini, ters=True)

    def _yinele(self, event=None):
        """Ctrl+Y: son geri alınan işlemi yeniden uygular ve grubu tekrar geri
        alma yığınına koyar."""
        return self._gecmis_uygula(self._yinele_yigini, self._geri_al_yigini, ters=False)

    def _sag_tik_menu_ac(self, event, r):
        self._editoru_bitir()  # açık düzenleyici varsa önce kaydet/kapat
        self._satir_sec(r)
        self._sag_tik_menu.tk_popup(event.x_root, event.y_root)

    def _hucre_ac(self, r, c, baslangic=None):
        """Hücre düzenleyicisini açar. `baslangic` doluysa (kullanıcı doğrudan
        yazmaya başladı) hücre boş açılır ve o karakterle devam eder — Excel'de
        seçili hücreye yazmaya başlamak içeriği değiştirmesiyle aynı."""
        # Aynı anda tek düzenleyici: yenisini açmadan önce açık olanı kapatıp kaydet
        self._editoru_bitir()
        if r not in self.satir_dbid:
            return
        lbl = self.hucre.get((r, c))
        if lbl is None:
            return
        self._aktif_hucre_ayarla(r, c, gorunur=True)
        alan = IZGARA_KOLONLAR[c - 1][0]
        # Etiketten okurken görsel oku sıyır — editöre "Gider  ▾" değil "Gider" gelsin
        etiket_ham = self._hucre_metni_al(c, lbl.cget("text"))
        mevcut = "" if baslangic else etiket_ham

        if alan == "tur":
            widget = ttk.Combobox(self.izgara, values=["Gelir", "Gider"],
                                  state="readonly", font=FONT, width=1)
            widget.set(self._onek_esle(["Gelir", "Gider"], baslangic, etiket_ham)
                       if baslangic else (mevcut or "Gider"))
            # Editör açıkken de harfe basmak listede dolaşsın (Gelir ↔ Gider)
            widget.bind("<Key>", lambda e, w=widget: self._combobox_harf(e, w))
        elif alan == "kategori":
            tur_degeri = self._hucre_metni_al(
                2, self.hucre[(r, 2)].cget("text")) or "Gider"
            kats = self._kategorileri_getir(tur_degeri)
            # readonly: kategori yalnızca listeden seçilebilir, serbest metin
            # yazılamaz (yazım hatası/yinelenen kategori oluşmasın diye) —
            # "tur" hücresiyle aynı kural.
            widget = ttk.Combobox(self.izgara, values=kats, state="readonly",
                                  font=FONT, width=1)
            widget.set(self._onek_esle(kats, baslangic, mevcut)
                       if baslangic else mevcut)
            # Editör açıkken de harfe basmak listede dolaşsın (tur ile aynı)
            widget.bind("<Key>", lambda e, w=widget: self._combobox_harf(e, w))
        elif alan == "tarih":
            # Yalnızca rakam ve nokta ayırıcı kabul et: harf/simge tuşları
            # hücreye hiç girmesin (tutar hücresiyle aynı kural).
            widget = self._entry(self.izgara, validate="key",
                                 validatecommand=(self.register(self._tarih_gecerli), "%P"))
            widget.insert(0, baslangic if baslangic else
                          (mevcut or self._varsayilan_tarih().strftime("%d.%m.%Y")))
        elif alan == "tutar":
            # Yalnızca sayı kabul et: harf/simge tuşları hücreye hiç girmesin
            widget = self._entry(self.izgara, validate="key",
                                 validatecommand=(self.register(self._tutar_gecerli), "%P"))
            widget.insert(0, baslangic if baslangic else
                          mevcut.replace("₺", "").replace("+", "")
                          .replace("−", "").replace("-", "").strip())
        else:  # aciklama
            widget = self._entry(self.izgara)
            widget.insert(0, baslangic if baslangic else mevcut)

        lbl.grid_remove()
        widget.grid(row=r, column=c, sticky="nsew", padx=(1, 0), pady=(1, 0))
        widget.focus_set()
        # tk.Entry, ttk.Entry'nin alt sınıfı DEĞİL — yalnızca ttk.Entry'ye bakmak
        # tarih/tutar/açıklama kutularında seçimi hiç çalıştırmıyordu
        if isinstance(widget, (tk.Entry, ttk.Entry)) and alan != "tur":
            if baslangic:
                widget.icursor("end")   # yazmaya devam: imleç sonda, seçim yok
            else:
                widget.select_range(0, "end")
        ed = {"widget": widget, "lbl": lbl, "r": r, "c": c, "alan": alan}
        self._aktif_ed = ed
        # Her olay kendi editörünü referans alır; eski editörden gelen gecikmiş
        # <FocusOut> yeni açılan editörü kapatmaz (çift tıklama sorununu önler)
        widget.bind("<Return>", lambda e, ed=ed: self._ed_gec(ed, -1 if e.state & 1 else 1, 0))
        widget.bind("<Tab>", lambda e, ed=ed: self._ed_gec(ed, 0, 1))
        widget.bind("<ISO_Left_Tab>", lambda e, ed=ed: self._ed_gec(ed, 0, -1))
        widget.bind("<Shift-Tab>", lambda e, ed=ed: self._ed_gec(ed, 0, -1))
        widget.bind("<Escape>", lambda e, ed=ed: self._editoru_iptal(ed))
        widget.bind("<FocusOut>", lambda e, ed=ed: self._editoru_bitir(ed))
        if isinstance(widget, ttk.Combobox):
            widget.bind("<<ComboboxSelected>>", lambda e, ed=ed: self._editoru_bitir(ed))

    def _combobox_harf(self, event, w):
        """Salt-okunur açılır listede harfe basınca eşleşen değere atlar."""
        if not event.char or not event.char.isprintable():
            return None
        w.set(self._onek_esle(list(w.cget("values")), event.char, w.get()))
        return "break"

    @staticmethod
    def _onek_esle(degerler, harf, mevcut):
        """Windows liste davranışı: basılan harfle başlayan değere atlar, aynı
        harfe tekrar basılınca eşleşenler arasında döner."""
        esles = [d for d in degerler if tr_kucuk(d).startswith(tr_kucuk(harf))]
        if not esles:
            return mevcut
        return esles[(esles.index(mevcut) + 1) % len(esles)] if mevcut in esles else esles[0]

    @staticmethod
    def _tarih_gecerli(metin):
        """Tarih hücresi tuş doğrulaması: yalnızca rakam ve GG.AA.YYYY
        ayırıcısı nokta kabul edilir; harf/simge hücreye hiç girmez. Kesin
        biçim/mantık denetimi (32.13.2026 gibi) kaydetme anında
        _satir_dogrula'nın işi — burada yalnızca ARA yazım değerlerine
        izin veriliyor."""
        if metin == "":
            return True
        if any(ch not in "0123456789." for ch in metin):
            return False
        return metin.count(".") <= 2

    @staticmethod
    def _tutar_gecerli(metin):
        """Tutar hücresi doğrulaması: yalnızca rakam, binlik ayırıcı nokta ve
        en fazla bir ondalık virgül. Boş değere izin verilir (silme için)."""
        if metin == "":
            return True
        if any(ch not in "0123456789.," for ch in metin):
            return False
        return metin.count(",") <= 1

    def _alt_satir(self, r):
        i = self._satir_indeksi(r)
        if i is None:
            return None
        return self._veri_satir_sirasi[i + 1] if i + 1 < len(self._veri_satir_sirasi) else None

    def _ed_gec(self, ed, dr, dc):
        """Enter → alt/üst satır, Tab → yan hücre. Excel'de olduğu gibi düzenleme
        kapanır ve yalnızca SEÇİM taşınır; yeni hücre düzenleme kipine girmez
        (yazmaya başlayınca zaten kendiliğinden açılır)."""
        self._editoru_bitir(ed)
        self._hucre_tasi(dr, dc, sar=bool(dc))
        return "break"

    def _editoru_bitir(self, ed=None):
        if ed is None:
            ed = self._aktif_ed
        if not ed or ed is not self._aktif_ed:
            return  # bu editör artık aktif değil (eskimiş olay) — yok say
        self._aktif_ed = None
        # Aktif hücre ve sütun vurgusu düzenleme bitince de durur (Excel'de
        # hücre seçili kalır); yalnızca düzenleme kipinden çıkılır
        w, lbl, r = ed["widget"], ed["lbl"], ed["r"]
        if not w.winfo_exists():
            return
        deger = self._turkce_duzelt(w.get().strip())
        # Tutar hücresinde çıkışta hemen "1.500,00 ₺" biçimine geç — satır
        # eksik olsa bile kullanıcı girdisinin sayı olarak tanındığını görsün.
        # (Satır tamamlanınca _satir_bicimle işareti de ekler: "−1.500,00 ₺".)
        if ed["alan"] == "tutar" and deger:
            sayi = tutar_coz(deger)
            if sayi is not None and sayi > 0:
                deger = para(sayi)
        w.destroy()
        # Odağı ızgaraya geri ver: Tab/Enter ile kapanışta zaten
        # _hucre_tasi -> _aktif_hucre_ayarla bunu yapıyordu, ama Tür/Kategori
        # açılır listesinden FARE ile seçim yapılınca (<<ComboboxSelected>>)
        # bu fonksiyon doğrudan çağrılıyor ve widget yok edilince klavye
        # odağı hiçbir yere gitmiyordu — sonraki hücreye yazarak geçmek
        # çalışmıyordu. Burada koşulsuz geri alınır.
        if self.izg_canvas.winfo_exists():
            self.izg_canvas.focus_set()
        c = ed["c"]
        if lbl.winfo_exists():
            lbl.config(text=self._hucre_metni_goster(c, deger))
            lbl.grid()  # gizlenen etiketi geri getir
        # Tür seçilir seçilmez satırı renklendir; satır henüz eksik olsa da
        # kullanıcı Gelir/Gider seçimini renkten görebilmeli
        if ed["alan"] == "tur" and r in self.satir_tur:
            self.satir_tur[r] = deger or None
            _, fg = self._satir_rengi(r, deger)
            for c in range(1, len(IZGARA_KOLONLAR) + 1):
                hucre = self.hucre.get((r, c))
                if hucre:
                    hucre.config(fg=fg)
        self._satiri_kaydet(r)

    def _editoru_iptal(self, ed=None):
        if ed is None:
            ed = self._aktif_ed
        if not ed or ed is not self._aktif_ed:
            return
        self._aktif_ed = None
        if ed["widget"].winfo_exists():
            ed["widget"].destroy()
        if ed["lbl"].winfo_exists():
            ed["lbl"].grid()
        self.izg_canvas.focus_set()
        return "break"

    def _satir_degerleri(self, r):
        # Hücrede gösterilen okları (▾) sıyırıp ham değeri döndür
        return [self._hucre_metni_al(c, self.hucre[(r, c)].cget("text")).strip()
                for c in range(1, len(IZGARA_KOLONLAR) + 1)]

    def _satir_dogrula(self, tarih_metni, tur, kategori, aciklama, tutar_metni, yeni_kayit):
        """Tek satırlık girdiyi doğrular, DB'ye yazılacak TEMİZ veriyi üretir.

        Bu, bir satırın veritabanına gitmeden önce geçtiği tek doğrulama
        kapısıdır — editör commit'i, çoklu hücre yapıştırma ve sütun
        temizleme hepsi burada biten _satiri_kaydet üzerinden geçer. UI'daki
        readonly Tür/Kategori açılır listesi kısıtı doğrulama SAYILMAZ (yapıştırma
        onu atlar) — kategori-tür eşleşmesi burada, veri seviyesinde denetlenir.

        Geri al/yinele buraya doğrudan uğramaz, ama yalnızca daha önce bu
        kapıdan geçmiş (dolayısıyla zaten temiz) veriyi tekrar oynatır.

        Döner üç parça: (tamam, sonuc, uyari_turu).
        tamam=True  -> sonuc = (tarih, tur, kategori, aciklama, tutar) — tarih bir date nesnesi.
        tamam=False -> sonuc = gerekçe (None ise henüz yazılmakta olan boş/yeni
                       satırdır, sessizce yoksayılmalı; dolu ise kullanıcıya
                       gösterilecek mesajdır).
        uyari_turu: "tarih" ise sonuc, ayrıca ayrı bir uyarı penceresinde de
                    gösterilmelidir (çağıran karar verir) — saçma/biçimsiz
                    bir tarih girişi, pasif kırmızı işaretten daha görünür
                    bir geri bildirim gerektiriyor. Diğer tüm durumlarda None."""
        eksikler = [ad for ad, deger in (("Tarih", tarih_metni), ("Tür", tur),
                                         ("Kategori", kategori), ("Tutar", tutar_metni))
                    if not deger]
        if eksikler:
            # Henüz kaydedilmemiş boş satırda bu olağandır (kullanıcı yazmayı
            # sürdürüyor) — uyarma; kayıtlı satırda ise eksiği bildir.
            return False, (None if yeni_kayit else
                           "Kaydedilmedi — eksik alan: " + ", ".join(eksikler)), None
        if tur not in ("Gelir", "Gider"):
            return False, "Kaydedilmedi — Tür yalnızca 'Gelir' ya da 'Gider' olabilir.", None
        if kategori not in self._kategorileri_getir(tur):
            # Readonly combobox'ta oluşamayan bir durum, ama yapıştırma bunu
            # atlayabiliyordu — kategori her zaman kendi türünün listesine ait
            # olmalı (S02/S33/S45).
            return False, (f"Kaydedilmedi — '{kategori}' geçerli bir {tur} "
                            "kategorisi değil; yalnızca listeden seçilebilir."), None
        try:
            tarih = datetime.strptime(tarih_metni, "%d.%m.%Y").date()
        except ValueError:
            return False, (f"Kaydedilmedi — '{tarih_metni}' geçerli bir tarih değil. "
                           "Tarih GG.AA.YYYY biçiminde olmalı (örn. 27.07.2026)."), "tarih"
        yil_ust = date.today().year + TARIH_YIL_UST_TOLERANS
        if not (TARIH_YIL_ALT_SINIR <= tarih.year <= yil_ust):
            return False, (f"Kaydedilmedi — {tarih.year} makul bir yıl değil "
                           f"(beklenen aralık: {TARIH_YIL_ALT_SINIR}-{yil_ust})."), "tarih"
        tutar = tutar_coz(tutar_metni)
        if tutar is None:
            return False, (f"Kaydedilmedi — tutar okunamadı ('{tutar_metni}'). "
                           "Örnek: 1.500,50  (nokta binlik, virgül kuruş ayırıcıdır)"), None
        if tutar <= 0:
            return False, "Kaydedilmedi — tutar sıfırdan büyük olmalı.", None
        return True, (tarih, tur, kategori, kontrol_karakterlerini_temizle(aciklama), tutar), None

    def _satiri_kaydet(self, r):
        """Satırı doğrular ve veritabanına yazar; başarılıysa yerinde biçimler.
        Tüm ızgarayı yeniden kurmaz — başka hücreye tıklama tek seferde çalışır.

        Geçersiz/eksik satır SİLİNMEZ: "kaydedilmedi" diye işaretlenir ve
        veritabanındaki son geçerli hali korunur. (Eskiden tarihi yanlış yazmak
        ya da bir hücreyi temizlemek kaydı sessizce siliyordu.) Silmek için
        satırı seçip Delete, sağ tık menüsü veya Sil düğmesi kullanılır."""
        if r not in self.satir_dbid:
            return
        tarih_metni, tur, kategori, aciklama, tutar_metni = self._satir_degerleri(r)
        yeni_kayit = self.satir_dbid.get(r) is None
        dbid = self.satir_dbid.get(r)

        # Tekil hücre kaydı da (paste/toplu temizleme gibi) _toplu_islem
        # koruması altında: satir_dbid'in ve geri-al bookkeeping'inin DB'ye
        # commit'ten SONRA değil, execute+commit ile birlikte tek bir atomik
        # birim olması gerekiyordu — eskiden commit patlarsa (disk dolu vb.)
        # satir_dbid ve geri-al yığını zaten yazılmış olurdu, DB'de karşılığı
        # olmayan "hayalet" bir kayda işaret ederdi. Koruma _satir_dogrula'yı
        # da KAPSAR: kategori-tür çapraz kontrolü bir SELECT çalıştırıyor
        # (_kategorileri_getir) ve DB kilitliyse (ör. başka bir bağlantı
        # BEGIN EXCLUSIVE tutuyorsa) bu da sqlite3.OperationalError
        # fırlatabiliyordu — önceden bu, hiçbir korumanın dışında kalıp
        # genel/belirsiz bir hataya düşüyordu.
        dbid_onceki = dbid
        yigin_uzunlugu_onceki = len(self._geri_al_yigini)
        try:
            tamam, sonuc, uyari_turu = self._satir_dogrula(
                tarih_metni, tur, kategori, aciklama, tutar_metni, yeni_kayit)
            if not tamam:
                self._satir_gecersiz(r, sonuc)
                # Saçma/biçimsiz bir tarih girişi pasif kırmızı işaretten daha
                # görünür bir geri bildirim gerektiriyor. Tekil hücre
                # düzenlemesinde hemen bir uyarı penceresi çıkar. Toplu bir
                # işlemin (paste) İÇİNDEYSEK tek tek pencere açmak yerine
                # satır numarasını _hucre_yapistir'in topladığı listeye
                # ekleriz — döngü bitince TEK bir özet pencerede gösterilir.
                if uyari_turu == "tarih":
                    if self._toplu_yazim:
                        liste = getattr(self, "_toplu_tarih_uyarilari", None)
                        if liste is not None:
                            no = self._satir_no.get(r)
                            if no is not None:
                                liste.append(no)
                    else:
                        self._grid_uyarisi("Geçersiz Tarih", sonuc)
                return
            self._satir_gecersiz(r, None)
            tarih, tur, kategori, aciklama, tutar = sonuc

            veriler = (tarih.isoformat(), tur, kategori, aciklama, tutar)
            eski = None
            if not yeni_kayit:
                eski = self.db.execute(
                    "SELECT tarih, tur, kategori, aciklama, tutar FROM kayitlar "
                    "WHERE id=?", (dbid,)).fetchone()
                degisti = (eski is None or eski[0] != veriler[0] or eski[1] != veriler[1]
                           or eski[2] != veriler[2] or (eski[3] or "") != veriler[3]
                           or abs(eski[4] - tutar) >= 0.005)
                if not degisti:
                    return  # değişiklik yok: dokunma

            # Excel gibi sessiz kaydetme — onay sorulmaz, yanlışlık Ctrl+Z ile alınır
            with self._toplu_islem():
                if yeni_kayit:
                    cur = self.db.execute(
                        "INSERT INTO kayitlar (tarih, tur, kategori, aciklama, tutar) "
                        "VALUES (?, ?, ?, ?, ?)", veriler)
                    self.satir_dbid[r] = cur.lastrowid
                    self._geri_al_kaydet(("ekle", cur.lastrowid, None, veriler))
                else:
                    self.db.execute("UPDATE kayitlar SET tarih=?, tur=?, kategori=?, "
                                    "aciklama=?, tutar=? WHERE id=?", veriler + (dbid,))
                    self._geri_al_kaydet(("guncelle", dbid, eski, veriler))
        except Exception:
            if self._toplu_yazim:
                # Daha dış bir toplu işlemin (paste/sütun temizleme) İÇİNDEYİZ;
                # işlem sınırının ve rollback/bookkeeping temizliğinin sahibi
                # o dış çağrı — onun except bloğu hallesin.
                raise
            # Bu çağrı kendi işlem sınırını sahiplendi: DB zaten _toplu_islem
            # tarafından rollback edildi, ama satir_dbid/geri-al yığını DB
            # dışında tutulduğundan burada elle geri alınmalı.
            if dbid_onceki is None:
                self.satir_dbid.pop(r, None)
            else:
                self.satir_dbid[r] = dbid_onceki
            del self._geri_al_yigini[yigin_uzunlugu_onceki:]
            _hata_logla(*sys.exc_info(), " (satır kaydetme)")
            self._yenile_guvenli()
            messagebox.showerror(
                "Kaydedilemedi",
                "Bu satır veritabanına yazılamadı; değişiklik kaydedilmedi, "
                "ekran veritabanıyla eşitlendi.\n\n"
                f"Ayrıntı %APPDATA%\\Cuzdan\\hata.log dosyasına kaydedildi.\n"
                f"Teknik ayrıntı: {_exc_ozet(*sys.exc_info()[:2])}")
            return

        # Kayıt geçerli ay/filtre ile eşleşmiyorsa ızgarada kalmamalı: aksi halde
        # satır görünür ama toplamlara girmez. Yeni yıl/ay varsa sekmesini de aç.
        self._yil_dugmesi_ekle(tarih.year)
        self._ay_bar_yenile()
        sql_f, p_f = self._filtreli_sorgu()
        gorunur = self.db.execute(f"SELECT 1 FROM ({sql_f}) WHERE id = ?",
                                  p_f + [self.satir_dbid[r]]).fetchone()
        if not gorunur:
            if self._toplu_yazim:
                # Toplu işlem (paste/sütun temizleme) İÇİNDEYİZ: satır DB'ye
                # zaten doğru kaydedildi, ama burada HEMEN yenile() çağırmak
                # _veri_satir_sirasi'ni sıfırdan kurar ve döngünün geri kalanı
                # hâlâ POZİSYON tabanlı stale bir indeks (baslangic+dr)
                # kullanıyor — sonraki satırlar YANLIŞ hücrelere yazılabiliyordu.
                # Kanıtlandı: var olan bir kaydın üzerine yapıştırırken arada
                # ay-dışı bir satır olunca, sonraki satır kendi hedefinin
                # yerine BOŞ bir satıra yazılıyor, asıl hedef öksüz kalıp DB'de
                # fazladan bir kayıt oluşuyordu. Batch bitince ÇAĞIRAN tek bir
                # yenile() yapacak; burada yalnızca sayıyoruz.
                sayac = getattr(self, "_toplu_gorunmez_sayisi", None)
                if sayac is not None:
                    self._toplu_gorunmez_sayisi = sayac + 1
                return
            messagebox.showinfo(
                "Kayıt Kaydedildi",
                f"Kayıt {tarih.strftime('%d.%m.%Y')} tarihiyle kaydedildi.\n"
                "Geçerli ay sekmesi/filtresi bu kaydı kapsamadığı için "
                "satır listeden kaldırıldı.")
            self.yenile()
            return

        # Boş satır dolunca yerine taze bir boş satır ekle (giriş yeri hep kalsın)
        if yeni_kayit:
            self._veri_satiri_yap(self._sonraki_r, None, None, ["", "", "", "", ""])
            self._sonraki_r += 1
            self._satir_no_yenile()

        isaret = "+" if tur == "Gelir" else "−"
        self._satir_bicimle(r, tur, [tarih.strftime("%d.%m.%Y"), tur, kategori,
                                     aciklama, f"{isaret}{para(tutar)}"])
        if kategori not in self.f_kategori.cget("values"):
            self.f_kategori.config(values=list(self.f_kategori.cget("values")) + [kategori])
        self._ozetleri_guncelle()

    def _ozetleri_guncelle(self):
        """Kartlardaki ve ızgaranın bakiye satırındaki değerleri (geçerli filtreye
        göre) veritabanından yeniden hesaplar."""
        sql, p = self._filtreli_sorgu()
        gelir = gider = 0.0
        for _, _, tur, _, _, tutar in self.db.execute(sql, p):
            if tur == "Gelir":
                gelir += tutar
            else:
                gider += tutar
        bakiye = gelir - gider
        self.l_gelir.config(text=para(gelir))
        self.l_gider.config(text=para(gider))
        self.l_bakiye.config(text=para(bakiye), fg=BLUE if bakiye >= 0 else RED)
        w = self.bakiye_hucre.get(5)
        if w:
            w.config(text=para(bakiye))

    def sil(self):
        self._editoru_bitir()
        self._kaydi_sil()

    def _satir_gecersiz(self, r, mesaj):
        """Satırı 'kaydedilmedi' olarak işaretler; `mesaj` None ise işareti
        kaldırır. İşaretli satırın numara hücresi kırmızı '!' gösterir ve
        gerekçe ızgaranın altındaki durum çubuğunda yazar."""
        if mesaj is None:
            self._gecersiz_satirlar.pop(r, None)
        else:
            # Kayıtlı bir satır İLK KEZ geçersize düşüyorsa ekran ile veritabanı
            # ayrışmıştır: veritabanı değişmediği için gruba işlem yazılmaz ve
            # Ctrl+Z bir önceki ALAKASIZ işlemi geri alıyordu. Görüntü-tazeleme
            # adımı yazılır; _geri_al bu türe dokunmaz, sonundaki yenile()
            # hücreleri veritabanındaki haliyle geri getirir.
            if (r not in self._gecersiz_satirlar
                    and self.satir_dbid.get(r) is not None):
                self._geri_al_kaydet(("goruntu", None, None, None))
            self._gecersiz_satirlar[r] = mesaj
        w = self.hucre.get((r, 0))
        if w and w.winfo_exists():
            no = self._satir_no.get(r)
            w.config(text="!" if mesaj else ("" if no is None else str(no)))
        self._satir_no_boya(r)
        self._durumu_guncelle()

    def _durumu_guncelle(self):
        """Durum çubuğu: önce kaydedilemeyen satırın gerekçesi (kırmızı),
        sonra görünüm kırpma uyarısı (kırmızı), o da yoksa arama kapsamı
        bildirimi (soluk)."""
        etiket = getattr(self, "durum_etiketi", None)
        if etiket is None or not etiket.winfo_exists():
            return
        if self._gecersiz_satirlar:
            aktif_r = self._aktif_hucre[0] if self._aktif_hucre else None
            mesaj = self._gecersiz_satirlar.get(aktif_r)
            if mesaj is None:
                mesaj = next(iter(self._gecersiz_satirlar.values()))
            sayi = len(self._gecersiz_satirlar)
            if sayi > 1:
                mesaj += f"   ({sayi} satır kaydedilmedi)"
            etiket.config(text="⚠ " + mesaj, fg=RED)
        elif getattr(self, "_liste_kirpildi_sayisi", 0):
            etiket.config(
                text=(f"⚠ Çok fazla sonuç: yalnızca en yeni "
                      f"{self.GORUNTULENECEK_SATIR_UST_SINIRI} kayıt gösteriliyor "
                      f"({self._liste_kirpildi_sayisi} kayıt gizli). Daraltmak için "
                      "arama/filtre kullanın."),
                fg=RED)
        elif self.f_ara.get().strip():
            etiket.config(text="🔎 Arama tüm kayıtlarda yapılıyor — ay/yıl seçimi "
                               "geçici olarak devre dışı.", fg=MUTED)
        else:
            etiket.config(text="", fg=RED)

    def _kaydi_sil(self, r=None, sor=True):
        if r is None:
            r = self._secili_satir
        dbid = self.satir_dbid.get(r) if r is not None else None
        if dbid is None:
            if sor:
                messagebox.showinfo("Seçim Yok", "Silmek için önce bir kayıt satırı seçin.")
            return
        if sor and not messagebox.askyesno(
                "Kaydı Sil", "Seçili kayıt kalıcı olarak silinsin mi?"):
            return
        eski = self.db.execute(
            "SELECT tarih, tur, kategori, aciklama, tutar FROM kayitlar WHERE id=?",
            (dbid,)).fetchone()
        self.db.execute("DELETE FROM kayitlar WHERE id=?", (dbid,))
        self.db.commit()
        if eski:
            self._geri_al_kaydet(("sil", dbid, eski, None))
        self.yenile()

    def _aramaya_odaklan(self, event=None):
        """Ctrl+F: Kayıtlar sekmesindeki arama kutusuna odaklanır ve mevcut
        metni seçer (hemen üzerine yazılabilsin). Kayıtlar sekmesi açık değilse
        önce ona geçer."""
        if hasattr(self, "_ust_sekme_sec") and hasattr(self, "_tab_kayit"):
            self._ust_sekme_sec(self._tab_kayit)
        self.f_ara.focus_set()
        self.f_ara.select_range(0, "end")
        return "break"

    def _arama_bekleyip_listele(self, event=None):
        """Arama kutusundaki hızlı ardışık tuş basımlarını tek bir listele()
        çağrısında birleştirir."""
        if self._arama_isi is not None:
            self.after_cancel(self._arama_isi)
        self._arama_isi = self.after(250, self._arama_simdi_listele)

    def _arama_simdi_listele(self):
        self._arama_isi = None
        self.listele()

    # ------------------------------------------------------------ Listeleme
    #: Kayıtlar ızgarası ve Sorgu sekmesi aynı temel SELECT üzerine filtre ekler.
    _KAYIT_SECIM_SQL = "SELECT id, tarih, tur, kategori, aciklama, tutar FROM kayitlar WHERE 1=1"

    @staticmethod
    def _arama_kosulu_ekle(sql, p, ara):
        """_filtreli_sorgu ve _sorgu_sql'de birebir aynı olan arama koşulunu
        ekler. trkucuk: SQLite LIKE'ı yalnızca ASCII harfleri katlar; "şeker"
        araması "Şeker" kaydını bulamıyordu."""
        if not ara:
            return sql, p
        sql += (" AND (trkucuk(aciklama) LIKE ? ESCAPE '\\' "
                "OR trkucuk(kategori) LIKE ? ESCAPE '\\')")
        kalip = like_kalip(tr_kucuk(ara))
        p += [kalip, kalip]
        return sql, p

    def _filtreli_sorgu(self):
        """Izgarayı, özet kartlarını ve Excel aktarımını besleyen tek sorgu.

        Kapsam: arama kutusu doluyken TÜM kayıtlar taranır (kullanıcı arama
        yaptığında seçili ayla sınırlı kalmasını beklemiyor), boşken seçili ay
        — ya da "Tüm Yıl" seçiliyse (secili_ay == 0) seçili yılın tamamı."""
        sql = self._KAYIT_SECIM_SQL
        p = []
        ara = self._turkce_duzelt(self.f_ara.get().strip())
        if not ara:
            if self.secili_ay:
                sql += " AND substr(tarih, 1, 7) = ?"
                p.append(f"{self.secili_yil}-{self.secili_ay:02d}")
            else:
                sql += " AND substr(tarih, 1, 4) = ?"
                p.append(str(self.secili_yil))
        if self.f_tur.get() not in ("", "Tümü"):
            sql += " AND tur = ?"
            p.append(self.f_tur.get())
        if self.f_kategori.get() not in ("", "Tümü"):
            sql += " AND kategori = ?"
            p.append(self.f_kategori.get())
        sql, p = self._arama_kosulu_ekle(sql, p, ara)
        if self._siralama == "tutar_azalan":
            sql += " ORDER BY tutar DESC, id DESC"
        elif self._siralama == "tutar_artan":
            sql += " ORDER BY tutar ASC, id ASC"
        else:
            sql += " ORDER BY tarih ASC, id ASC"
        return sql, p

    @staticmethod
    def _ay_adi(kod):  # "2026-07" -> "Temmuz 2026"
        y, a = kod.split("-")
        return f"{AYLAR[int(a) - 1]} {y}"

    def yenile(self):
        yillar_db = {int(r[0][:4]) for r in self.db.execute(
                "SELECT DISTINCT substr(tarih, 1, 4) FROM kayitlar")}
        for y in yillar_db:
            self._yil_dugmesi_ekle(y)
        self._yil_sekmelerini_temizle(yillar_db)
        # Seçili yılda yeni veri gelmiş olabilir (örn. yapıştırma/geri yükleme
        # ile) — görünür ay listesi buna göre tazelenmeli
        self._ay_bar_yenile()

        katlar = [r[0] for r in self.db.execute(
            "SELECT DISTINCT kategori FROM kayitlar ORDER BY 1")]
        mevcut_kat = self.f_kategori.get()
        self.f_kategori.config(values=["Tümü"] + katlar)
        if not mevcut_kat or (mevcut_kat != "Tümü" and mevcut_kat not in katlar):
            self.f_kategori.set("Tümü")

        self.listele()
        self.yil_ozet_ciz()
        self.grafik_ciz()

    BOS_SATIR_SAYISI = 20  # ızgaranın altındaki boş alanı daraltıp daha çok satır göstermek için

    # Geçici güvenlik sınırı: ızgara sanallaştırma KULLANMIYOR, her satır
    # gerçek Tk widget'ları (Label/Entry/Combobox). Binlerce eşleşmeyi tek
    # seferde çizmeye çalışmak arayüzü dondurabilir (bkz. denetim raporu
    # S57/S58). Kalıcı çözüm sanallaştırma; bu yalnızca çökmeyi/donmayı
    # önleyen geçici bir üst sınırdır — kapsam bilinçli olarak dışında.
    GORUNTULENECEK_SATIR_UST_SINIRI = 2000

    def listele(self):
        self._editoru_iptal()
        # Tazeleme sonrası aktif hücre aynı konumda kalsın (silme/geri alma da
        # buradan geçtiği için seçim kaybolmuyor)
        onceki = self._aktif_hucre
        onceki_sira = self._satir_indeksi(onceki[0]) if onceki else None
        for w in self.izgara.winfo_children():
            w.destroy()
        for w in self.bakiye_bar.winfo_children():
            w.destroy()
        self.bakiye_hucre.clear()
        self.hucre.clear()
        self.satir_dbid.clear()
        self.satir_tur.clear()
        self._veri_satir_sirasi.clear()
        self._satir_no.clear()
        self._gecersiz_satirlar.clear()
        self._vurgulu_hucreler.clear()
        self._secili_satir = None
        self._secili_sutun = None
        self._aktif_hucre = None
        self._secim_kipi = "hucre"
        self._satir_araligi_capa = None
        self._secili_araligi_satirlari = []

        # Alan başlıkları satırı (numarasız, sabit) — sütun genişliği bu başlık
        # hücrelerinin sağ kenarından sürüklenerek Excel'deki gibi ayarlanır
        sira_w = self._hucre(0, 0, "Sıra", SURF2, MUTED)
        sira_w.config(cursor="hand2")
        sira_w.bind("<Button-1>", lambda e: self._sira_basligina_tikla())
        for c, (_, bas, _, _) in enumerate(IZGARA_KOLONLAR, start=1):
            w = self._hucre(0, c, bas, SURF2, FG)
            w.config(cursor="")
            w.bind("<Motion>", lambda e, cc=c: self._kolon_kenar_hover(e, cc))
            w.bind("<Leave>", lambda e: e.widget.config(cursor=""))
            w.bind("<Button-1>", lambda e, cc=c: self._baslik_tikla(e, cc))
            w.bind("<B1-Motion>", lambda e, cc=c: self._kolon_resize_suruklet(e, cc))
            w.bind("<ButtonRelease-1>", lambda e, cc=c: self._kolon_resize_birak(e, cc))
            w.bind("<Double-Button-1>", lambda e, cc=c: self._baslik_cift_tikla(e, cc))

        sql, p = self._filtreli_sorgu()
        gelir = gider = 0.0
        tum_satirlar = self.db.execute(sql, p).fetchall()
        for _, tarih, tur, kat, acik, tutar in tum_satirlar:
            if tur == "Gelir":
                gelir += tutar
            else:
                gider += tutar
        # Toplamlar/özet her zaman TAM sonuç kümesi üzerinden hesaplanır
        # (yukarıda); yalnızca ızgaraya ÇİZİLEN satır sayısı sınırlanır.
        sinir = self.GORUNTULENECEK_SATIR_UST_SINIRI
        self._liste_kirpildi_sayisi = max(0, len(tum_satirlar) - sinir)
        r = 1
        for kid, tarih, tur, kat, acik, tutar in tum_satirlar[:sinir]:
            isaret = "+" if tur == "Gelir" else "−"
            self._veri_satiri_yap(r, kid, tur, [
                datetime.fromisoformat(tarih).strftime("%d.%m.%Y"),
                tur, kat, acik, f"{isaret}{para(tutar)}"])
            r += 1
        for _ in range(self.BOS_SATIR_SAYISI):
            self._veri_satiri_yap(r, None, None, ["", "", "", "", ""])
            r += 1
        self._sonraki_r = r

        bakiye = gelir - gider
        for c in range(6):
            metin = "Bakiye" if c == 4 else (para(bakiye) if c == 5 else "")
            lbl = tk.Label(self.bakiye_bar, text=metin, bg=SURF2, fg=FG,
                          font=FONT_B, anchor="center", padx=6, pady=5)
            lbl.grid(row=0, column=c, sticky="nsew", padx=(1, 0), pady=(1, 0))
            self.bakiye_hucre[c] = lbl

        self.l_gelir.config(text=para(gelir))
        self.l_gider.config(text=para(gider))
        self.l_bakiye.config(text=para(bakiye), fg=BLUE if bakiye >= 0 else RED)
        self.izgara.update_idletasks()
        self.izg_canvas.configure(scrollregion=self.izg_canvas.bbox("all"))

        # Aktif hücreyi geri koy (yoksa ilk hücreyi seç) — ızgara her zaman
        # klavyeye hazır olmalı
        if self._veri_satir_sirasi:
            sira = min(onceki_sira or 0, len(self._veri_satir_sirasi) - 1)
            sutun = onceki[1] if onceki else 1
            self._aktif_hucre_ayarla(self._veri_satir_sirasi[sira], sutun,
                                     gorunur=False)
        self._durumu_guncelle()

    # ------------------------------------------------------------ Yıllık Özet
    def yil_ozet_ciz(self):
        yil = self.secili_yil
        self.yil_ozet_baslik.config(text=f"{yil} Yılı Özeti")
        for w in self.yil_ozet_f.winfo_children():
            w.destroy()

        # Önceki yıllardan devreden bakiye
        devir = self.db.execute(
            "SELECT COALESCE(SUM(CASE WHEN tur='Gelir' THEN tutar ELSE -tutar END), 0) "
            "FROM kayitlar WHERE tarih < ?", (f"{yil}-01-01",)).fetchone()[0]

        aylik = {a: [0.0, 0.0] for a in range(1, 13)}
        for ay_kodu, tur, toplam in self.db.execute(
                "SELECT substr(tarih, 6, 2), tur, SUM(tutar) FROM kayitlar "
                "WHERE substr(tarih, 1, 4) = ? GROUP BY 1, 2", (str(yil),)):
            aylik[int(ay_kodu)][0 if tur == "Gelir" else 1] = toplam

        basliklar = ("Ay", "Gelir", "Gider", "Aylık Fark", "Genel Bakiye")
        genislik = (12, 16, 16, 16, 18)
        for kolon in range(5):
            self.yil_ozet_f.columnconfigure(kolon, weight=1 if kolon else 0)

        def hucre(satir, kolon, metin, renk=FG, koyu=False, arka=None, hiza="e"):
            lbl = tk.Label(self.yil_ozet_f, text=metin, bg=arka or BG, fg=renk,
                           font=FONT_B if koyu else FONT, anchor="w" if hiza == "w" else "e",
                           padx=10, pady=5, width=genislik[kolon])
            lbl.grid(row=satir, column=kolon, sticky="nsew")
            return lbl

        for kolon, b in enumerate(basliklar):
            hucre(0, kolon, b, renk=BTN_FG, koyu=True, arka=BLUE,
                  hiza="w" if kolon == 0 else "e")

        satir_no = 1
        running = devir
        toplam_gelir = toplam_gider = 0.0

        if abs(devir) > 0.005:
            arka = ZEBRA
            hucre(satir_no, 0, "Devir", arka=arka, hiza="w", koyu=True)
            hucre(satir_no, 1, "", arka=arka)
            hucre(satir_no, 2, "", arka=arka)
            hucre(satir_no, 3, "", arka=arka)
            hucre(satir_no, 4, para(devir), koyu=True, arka=arka,
                  renk=BLUE if devir >= 0 else RED)
            satir_no += 1

        for ay in range(1, 13):
            g, gd = aylik[ay]
            if g == 0 and gd == 0:
                continue
            fark = g - gd
            running += fark
            toplam_gelir += g
            toplam_gider += gd
            arka = ZEBRA if satir_no % 2 == 0 else BG
            hucre(satir_no, 0, AYLAR[ay - 1], arka=arka, hiza="w")
            hucre(satir_no, 1, para(g), renk=GREEN, arka=arka)
            hucre(satir_no, 2, para(gd), renk=RED, arka=arka)
            hucre(satir_no, 3, ("+" if fark >= 0 else "−") + para(abs(fark)),
                  renk=GREEN if fark >= 0 else RED, arka=arka)
            hucre(satir_no, 4, para(running), koyu=True, arka=arka,
                  renk=BLUE if running >= 0 else RED)
            satir_no += 1

        if satir_no == 1 or (satir_no == 2 and abs(devir) > 0.005):
            tk.Label(self.yil_ozet_f, text=f"\n{yil} yılında henüz kayıt yok.",
                     bg=BG, fg=MUTED, font=FONT_HEAD).grid(
                         row=satir_no, column=0, columnspan=5, pady=20)
            return

        fark_t = toplam_gelir - toplam_gider
        hucre(satir_no, 0, "Yıl Toplamı", koyu=True, arka=PANEL, hiza="w")
        hucre(satir_no, 1, para(toplam_gelir), renk=GREEN, koyu=True, arka=PANEL)
        hucre(satir_no, 2, para(toplam_gider), renk=RED, koyu=True, arka=PANEL)
        hucre(satir_no, 3, ("+" if fark_t >= 0 else "−") + para(abs(fark_t)),
              renk=GREEN if fark_t >= 0 else RED, koyu=True, arka=PANEL)
        hucre(satir_no, 4, para(running), koyu=True, arka=PANEL,
              renk=BLUE if running >= 0 else RED)

    # ------------------------------------------------------------ Grafik
    def _grafik_aralik_sec(self, ay):
        self.grafik_aralik = ay
        self._grafik_dugme_boya()
        self.grafik_ciz()

    def _grafik_dugme_boya(self):
        for ay, b in self.grafik_dugmeleri.items():
            if ay == self.grafik_aralik:
                b.config(bg=BLUE, fg=BTN_FG, activebackground=BLUE)
            else:
                b.config(bg=PANEL, fg=MUTED, activebackground=SURF2)

    def _grafik_kip_sec(self, kip):
        self.grafik_kip = kip
        self._grafik_kip_boya()
        self.grafik_ciz()

    def _grafik_kip_boya(self):
        for kip, b in self.grafik_kip_dugmeleri.items():
            if kip == self.grafik_kip:
                b.config(bg=BLUE, fg=BTN_FG, activebackground=BLUE)
            else:
                b.config(bg=PANEL, fg=MUTED, activebackground=SURF2)

    def _grafik_ay_penceresi(self):
        """Grafik aralığına (grafik_aralik) göre gösterilecek ay kodları
        (YYYY-MM): veri bulunan ayların son N tanesi. Trend ve kategori
        grafikleri aynı pencereyi kullanır."""
        aylar = [r[0] for r in self.db.execute(
            "SELECT DISTINCT substr(tarih, 1, 7) FROM kayitlar ORDER BY 1")]
        return aylar[-self.grafik_aralik:]

    def _grafik_aralik_adi(self):
        return {3: "Son 3 Ayın", 6: "Son 6 Ayın", 12: "Son 1 Yılın"}.get(
            self.grafik_aralik, "Tüm Zamanların")

    def grafik_ciz(self):
        """Grafik sekmesini seçili kipe göre çizer (aylık trend / kategori
        dağılımı). Ortak tuval hazırlığı burada yapılır."""
        c = self.grafik
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 50 or h < 50:
            return
        if getattr(self, "grafik_kip", "trend") == "trend":
            self._grafik_trend_ciz(c, w, h)
        else:
            self._grafik_kategori_ciz(c, w, h, self.grafik_kip)

    def _grafik_trend_ciz(self, c, w, h):
        veriler = {}  # kod -> [gelir, gider]
        for kod, tur, toplam in self.db.execute(
                "SELECT substr(tarih, 1, 7), tur, SUM(tutar) FROM kayitlar "
                "GROUP BY 1, 2"):
            veriler.setdefault(kod, [0.0, 0.0])
            veriler[kod][0 if tur == "Gelir" else 1] = toplam
        aylar = sorted(veriler)[-self.grafik_aralik:]

        c.create_text(w / 2, 24, text=f"{self._grafik_aralik_adi()} Gelir / Gider Özeti",
                      fill=FG, font=FONT_HEAD)
        # Gösterge
        c.create_rectangle(w / 2 - 110, 44, w / 2 - 94, 58, fill=GREEN, width=0)
        c.create_text(w / 2 - 88, 51, text="Gelir", fill=MUTED, font=FONT, anchor="w")
        c.create_rectangle(w / 2 + 20, 44, w / 2 + 36, 58, fill=RED, width=0)
        c.create_text(w / 2 + 42, 51, text="Gider", fill=MUTED, font=FONT, anchor="w")

        if not aylar:
            c.create_text(w / 2, h / 2, text="Henüz kayıt yok.\nSol panelden ilk kaydınızı ekleyin.",
                          fill=MUTED, font=FONT_HEAD, justify="center")
            return

        ust, alt, kenar = 80, h - 50, 60
        # Ölçek YALNIZCA çizilen aylara göre belirlenir; tüm veriye bakmak, uzak
        # geçmişteki büyük bir ay yüzünden seçili aralığın çubuklarını birkaç
        # piksele indiriyordu
        maks = max(max(veriler[kod]) for kod in aylar) or 1
        alan_w = (w - 2 * kenar) / len(aylar)
        bar_w = min(44, alan_w / 3)

        # yatay kılavuz çizgileri
        for oran in (0.25, 0.5, 0.75, 1.0):
            y = alt - (alt - ust) * oran
            c.create_line(kenar, y, w - kenar, y, fill=SURF2, dash=(2, 4))
            c.create_text(kenar - 8, y, text=para(maks * oran), fill=MUTED,
                          font=("Segoe UI", 8), anchor="e")
        c.create_line(kenar, alt, w - kenar, alt, fill=SURF2)

        cok = len(aylar) > 7  # kalabalıkta kısa etiket ve rakam gösterme
        for i, kod in enumerate(aylar):
            merkez = kenar + alan_w * (i + 0.5)
            g, gd = veriler[kod]
            for j, (deger, renk) in enumerate(((g, GREEN), (gd, RED))):
                x0 = merkez - bar_w - 3 + j * (bar_w + 6)
                yb = alt - (alt - ust) * (deger / maks)
                if deger > 0:
                    c.create_rectangle(x0, yb, x0 + bar_w, alt, fill=renk, width=0)
                    if not cok:
                        c.create_text(x0 + bar_w / 2, yb - 10, text=para(deger),
                                      fill=renk, font=("Segoe UI", 8, "bold"))
            y2, a2 = kod.split("-")
            etiket = (f"{AYLAR[int(a2) - 1][:3]} {y2[2:]}" if cok
                      else self._ay_adi(kod))
            c.create_text(merkez, alt + 16, text=etiket, fill=MUTED,
                          font=("Segoe UI", 8) if cok else FONT)

    def _grafik_kategori_ciz(self, c, w, h, kip):
        """Seçili aralıkta gider/gelir toplamını kategoriye göre yatay çubuklarla
        çizer ("param nereye gidiyor?"). Çubuklar büyükten küçüğe sıralı; her
        çubuğun yanında tutar ve toplama oranı (%) yazar."""
        ad = "Gelir" if kip == "gelir" else "Gider"
        renk = GREEN if kip == "gelir" else RED
        c.create_text(w / 2, 24,
                      text=f"{self._grafik_aralik_adi()} {ad} Dağılımı — Kategoriye Göre",
                      fill=FG, font=FONT_HEAD)

        aylar = self._grafik_ay_penceresi()
        if not aylar:
            c.create_text(w / 2, h / 2,
                          text="Henüz kayıt yok.\nSol panelden ilk kaydınızı ekleyin.",
                          fill=MUTED, font=FONT_HEAD, justify="center")
            return
        isaretler = ",".join("?" * len(aylar))
        satirlar = self.db.execute(
            f"SELECT kategori, SUM(tutar) FROM kayitlar WHERE tur = ? "
            f"AND substr(tarih, 1, 7) IN ({isaretler}) "
            f"GROUP BY kategori ORDER BY 2 DESC", [ad] + aylar).fetchall()
        if not satirlar:
            c.create_text(w / 2, h / 2,
                          text=f"Seçili aralıkta {ad.lower()} kaydı yok.",
                          fill=MUTED, font=FONT_HEAD, justify="center")
            return

        toplam = sum(t for _, t in satirlar) or 1
        maks = satirlar[0][1] or 1
        ust = 64
        # Çok kategori olduğunda satırlar ekrana sığsın diye satır yüksekliği
        # kullanılabilir alandan pay edilir (üst sınır 46 px)
        satir_h = min(46, max(18, (h - ust - 24) / len(satirlar)))
        etiket_sag = 150                 # kategori adları bu x'te sağa yaslanır
        bar_sol = etiket_sag + 12
        bar_alan = max(40, w - bar_sol - 190)  # sağda tutar + yüzde için yer
        for i, (kat, tutar) in enumerate(satirlar):
            y = ust + i * satir_h + satir_h / 2
            c.create_text(etiket_sag, y, text=kat, fill=FG, font=FONT, anchor="e")
            bar_w = bar_alan * (tutar / maks)
            c.create_rectangle(bar_sol, y - satir_h * 0.32,
                               bar_sol + bar_w, y + satir_h * 0.32,
                               fill=renk, width=0)
            yuzde = 100 * tutar / toplam
            c.create_text(bar_sol + bar_w + 10, y,
                          text=f"{para(tutar)}  ({yuzde:.0f}%)",
                          fill=MUTED, font=("Segoe UI", 9), anchor="w")

    # ------------------------------------------------------------ Sorgu
    # Hazır tarih aralıkları: kod -> etiket. Kaydedilirken kod saklanır ki
    # "Son 12 Ay" gibi kayan bir aralığın anlamı zamanla korunsun.
    SORGU_ARALIKLARI = [
        ("bu_ay",   "Bu Ay"),
        ("son_3",   "Son 3 Ay"),
        ("son_6",   "Son 6 Ay"),
        ("son_12",  "Son 12 Ay"),
        ("bu_yil",  "Bu Yıl"),
        ("tumu",    "Tümü"),
        ("ozel",    "Özel"),
    ]

    def _sorgu_varsayilan_durum(self):
        """Yeni sorgu ekranı ilk açıldığında görünecek başlangıç durumu."""
        return {
            "aralik": "son_12",
            "baslangic": "",   # yalnızca aralik == 'ozel' iken kullanılır
            "bitis": "",
            "tur": "Tümü",
            "kategoriler": [], # boş liste = tüm kategoriler
            "ara": "",
            "min": "",
            "max": "",
        }

    def _sorgu_arayuzu_kur(self, parent):
        """Sorgu sekmesinin arayüzünü kurar. Widget'lar self._sorgu_* altına
        yazılır ki hem sorgu çalıştırma hem de kaydet/yükle bunları okuyabilsin.

        Düzen bilinçli olarak iki katmana ayrılır: sık kullanılan filtreler
        (Tarih, Tür, Ara) her zaman görünür tek bir kenarlıklı panelde durur;
        seyrek kullanılan filtreler (Kategoriler, Tutar aralığı) panel
        kalabalıklaşmasın diye "Gelişmiş Filtreler" başlığının altında
        varsayılan kapalı gelir. Filtre bloğu, sonuç listesinden görsel
        olarak ayrılsın diye kendi kenarlıklı kartına alınır (eskiden aynı
        düz arka plan üzerinde art arda 4 satır kontrol vardı — kalabalık
        görünüyordu)."""
        self._sorgu_durum = self._sorgu_varsayilan_durum()
        self._sorgu_aralik_dugmeleri = {}
        self._sorgu_tur_dugmeleri = {}
        # Seçili kategoriler _sorgu_durum["kategoriler"] içinde tutulur;
        # burada yalnızca ekrandaki chip widget'larını kaydediyoruz.
        self._sorgu_kat_chipleri = {}       # ad -> chip Frame
        self._sorgu_gelismis_acik = False

        # Filtre kartı: sonuç listesinden ayrı, kenarlıklı, hafif farklı
        # zeminli (PANEL) bir blok — geri kalan sekmelerdeki kart tarzıyla tutarlı.
        filtre_panel = tk.Frame(parent, bg=PANEL, highlightthickness=1,
                                highlightbackground=SURF2)
        filtre_panel.pack(fill="x", padx=14, pady=(14, 10))

        # Satır 1: tarih aralığı çipleri
        self._sorgu_f1 = tk.Frame(filtre_panel, bg=PANEL)
        self._sorgu_f1.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(self._sorgu_f1, text="Tarih:", bg=PANEL, fg=MUTED, font=FONT_B
                 ).pack(side="left", padx=(0, 8))
        for kod, etiket in self.SORGU_ARALIKLARI:
            b = YuvarlakButon(self._sorgu_f1, text=etiket, font=FONT, padx=10, pady=4,
                              bg=SURFACE, fg=MUTED, activebackground=SURF2,
                              activeforeground=FG, border=SURF2,
                              command=lambda k=kod: self._sorgu_aralik_sec(k))
            b.pack(side="left", padx=(0, 4))
            self._sorgu_aralik_dugmeleri[kod] = b

        # Özel aralık satırı — YALNIZCA "Özel" seçiliyken görünür. Frame
        # oluşturulur ama pack edilmez; _sorgu_aralik_sec pack/pack_forget yapar.
        self._sorgu_ozel_f = tk.Frame(filtre_panel, bg=PANEL)
        tk.Label(self._sorgu_ozel_f, text="", bg=PANEL, width=6).pack(side="left")
        self._sorgu_bas = self._entry(self._sorgu_ozel_f, width=12)
        self._sorgu_bas.pack(side="left", padx=(0, 2), ipady=2)
        YuvarlakButon(self._sorgu_ozel_f, text="📅",
                     command=lambda: self._takvim_ac(self._sorgu_bas),
                     bg=SURF2, fg=FG, activebackground=BLUE, activeforeground=BTN_FG,
                     font=("Segoe UI", 9), padx=6, pady=2, border=SURF2
                     ).pack(side="left", padx=(0, 6))
        tk.Label(self._sorgu_ozel_f, text="—", bg=PANEL, fg=MUTED
                 ).pack(side="left", padx=4)
        self._sorgu_bit = self._entry(self._sorgu_ozel_f, width=12)
        self._sorgu_bit.pack(side="left", padx=(0, 2), ipady=2)
        YuvarlakButon(self._sorgu_ozel_f, text="📅",
                     command=lambda: self._takvim_ac(self._sorgu_bit),
                     bg=SURF2, fg=FG, activebackground=BLUE, activeforeground=BTN_FG,
                     font=("Segoe UI", 9), padx=6, pady=2, border=SURF2
                     ).pack(side="left")
        tk.Label(self._sorgu_ozel_f, text="GG.AA.YYYY", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8)).pack(side="left", padx=(8, 0))

        # Satır 2: tür + arama — her zaman görünür ikinci temel filtre satırı
        # Otomatik uygula: filtre kutusunda odak kaybı ya da Enter sorguyu tazeler.
        # "Uygula" düğmesi bu yüzden gerek yok — arayüz daha temiz.
        f2 = tk.Frame(filtre_panel, bg=PANEL)
        f2.pack(fill="x", padx=12, pady=(0, 4))
        tk.Label(f2, text="Tür:", bg=PANEL, fg=MUTED, font=FONT_B).pack(side="left", padx=(0, 8))
        for et, _ in (("Tümü", BLUE), ("Gelir", GREEN), ("Gider", RED)):
            b = YuvarlakButon(f2, text=et, font=FONT_B, padx=14, pady=4,
                              bg=SURFACE, fg=MUTED, activebackground=SURF2,
                              activeforeground=FG, border=SURF2,
                              command=lambda t=et: self._sorgu_tur_sec(t))
            b.pack(side="left", padx=(0, 4))
            self._sorgu_tur_dugmeleri[et] = b

        tk.Label(f2, text="   Ara:", bg=PANEL, fg=MUTED, font=FONT_B).pack(side="left")
        self._sorgu_ara = self._entry(f2, width=22)
        self._sorgu_ara.pack(side="left", padx=(6, 0), ipady=2)

        # Satır 3: "Gelişmiş Filtreler" aç/kapa — Kategoriler ve Tutar aralığı
        # seyrek kullanılır, varsayılan kapalı gelir; kapalıyken de bir filtre
        # aktifse düğme metninde "•" ile hatırlatılır (gizli aktif filtre
        # kafa karıştırmasın diye).
        gelismis_satiri = tk.Frame(filtre_panel, bg=PANEL)
        gelismis_satiri.pack(fill="x", padx=12, pady=(2, 4))
        self._sorgu_gelismis_btn = YuvarlakButon(
            gelismis_satiri, text="Gelişmiş Filtreler ▾", font=("Segoe UI", 9),
            padx=10, pady=3, bg=PANEL, fg=MUTED, activebackground=SURF2,
            activeforeground=FG, border=SURF2, command=self._sorgu_gelismis_ac_kapa)
        self._sorgu_gelismis_btn.pack(side="left")
        self._sorgu_gelismis_satiri = gelismis_satiri

        # Gelişmiş içerik: kapalı başlar, _sorgu_gelismis_ac_kapa pack/pack_forget yapar
        self._sorgu_gelismis_f = tk.Frame(filtre_panel, bg=PANEL)

        tutar_f = tk.Frame(self._sorgu_gelismis_f, bg=PANEL)
        tutar_f.pack(fill="x", pady=(2, 6))
        tk.Label(tutar_f, text="Tutar:", bg=PANEL, fg=MUTED, font=FONT_B).pack(side="left")
        self._sorgu_min = self._entry(tutar_f, width=10)
        self._sorgu_min.pack(side="left", padx=(6, 4), ipady=2)
        tk.Label(tutar_f, text="–", bg=PANEL, fg=MUTED).pack(side="left")
        self._sorgu_max = self._entry(tutar_f, width=10)
        self._sorgu_max.pack(side="left", padx=(4, 0), ipady=2)

        kat_f = tk.Frame(self._sorgu_gelismis_f, bg=PANEL)
        kat_f.pack(fill="x", pady=(0, 8))
        tk.Label(kat_f, text="Kategoriler:", bg=PANEL, fg=MUTED, font=FONT_B
                 ).pack(side="left", padx=(0, 8), anchor="n")
        self._sorgu_kat_frame = tk.Frame(kat_f, bg=SURFACE, padx=4, pady=2)
        self._sorgu_kat_frame.pack(side="left", fill="x", expand=True)

        for e in (self._sorgu_ara, self._sorgu_min, self._sorgu_max,
                  self._sorgu_bas, self._sorgu_bit):
            e.bind("<Return>", lambda ev: self.sorguyu_calistir())
            e.bind("<FocusOut>", lambda ev: self.sorguyu_calistir())

        # Satır 4: aksiyonlar — Sıfırla solda, kayıtlı sorgu ortada, Excel sağda
        f4 = tk.Frame(filtre_panel, bg=PANEL)
        f4.pack(fill="x", padx=12, pady=(4, 12))
        self._btn(f4, "Sıfırla", self._sorgu_sifirla, SURFACE, FG).pack(side="left")
        # Kayıtlı sorgu: seç → yükle, 💾 → kaydet, ✕ → sil (kompakt)
        tk.Label(f4, text="Kayıtlı sorgu:", bg=PANEL, fg=MUTED, font=FONT_B
                 ).pack(side="left", padx=(20, 6))
        self._sorgu_kayitli = ttk.Combobox(f4, state="readonly", width=18, font=FONT)
        self._sorgu_kayitli.pack(side="left")
        self._sorgu_kayitli.bind("<<ComboboxSelected>>",
                                 lambda e: self._sorgu_yukle())
        YuvarlakButon(f4, text="💾", command=self._sorgu_kaydet, bg=SURFACE, fg=FG,
                     font=FONT_B, padx=8, pady=3, border=SURF2
                     ).pack(side="left", padx=(4, 0))
        YuvarlakButon(f4, text="✕", command=self._sorgu_sil, bg=SURFACE, fg=FG,
                     font=FONT_B, padx=8, pady=3, border=SURF2
                     ).pack(side="left", padx=(2, 0))
        self._btn(f4, "📊 Excel'e Aktar", self._sorgu_excel_aktar,
                  SURFACE, FG).pack(side="right")

        # Özet kartları
        kartlar = tk.Frame(parent, bg=BG)
        kartlar.pack(fill="x", padx=14, pady=(0, 10))
        self._sorgu_kart_toplam = self._kart(kartlar, 0, "Toplam", BLUE)
        self._sorgu_kart_ort = self._kart(kartlar, 1, "Aylık Ortalama", FG)
        self._sorgu_kart_sayi = self._kart(kartlar, 2, "Kayıt", FG)
        self._sorgu_kart_maks = self._kart(kartlar, 3, "En Büyük", FG)

        # Sonuç listesi
        liste_dis = YuvarlakPanel(parent, bg=SURF2, radius=8)
        liste_dis.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        kolonlar = ("no", "tarih", "tur", "kategori", "aciklama", "tutar")
        self._sorgu_liste = ttk.Treeview(liste_dis.ic, columns=kolonlar,
                                         show="headings", style="Kategori.Treeview")
        for k, baslik, gen, hiza in (
                ("no", "#", 40, "e"),
                ("tarih", "Tarih", 90, "center"),
                ("tur", "Tür", 70, "center"),
                ("kategori", "Kategori", 120, "w"),
                ("aciklama", "Açıklama", 260, "w"),
                ("tutar", "Tutar", 130, "e")):
            self._sorgu_liste.heading(k, text=baslik)
            self._sorgu_liste.column(k, width=gen, anchor=hiza, stretch=(k == "aciklama"))
        self._sorgu_liste.tag_configure("gelir", foreground=GREEN)
        self._sorgu_liste.tag_configure("gider", foreground=RED)
        sb = ttk.Scrollbar(liste_dis.ic, orient="vertical",
                           command=self._sorgu_liste.yview)
        self._sorgu_liste.configure(yscrollcommand=sb.set)
        self._sorgu_liste.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self._sorgu_kategorileri_yenile()
        self._sorgu_kayitlilari_yenile()
        self._sorgu_aralik_sec(self._sorgu_durum["aralik"], calistirma=False)
        self._sorgu_tur_sec(self._sorgu_durum["tur"], calistirma=False)

    # ---- Sorgu: küçük yardımcılar
    def _sorgu_aralik_sec(self, kod, calistirma=True):
        self._sorgu_durum["aralik"] = kod
        for k, b in self._sorgu_aralik_dugmeleri.items():
            self._dugme_boya(b, k == kod)
        # Özel iken tarih satırı görünür (aralık düğmelerinin hemen altına
        # yerleşir), diğer aralıklarda ekrandan tamamen kaldırılır — arayüz
        # gereksiz iki satır kalabalık taşımasın.
        if hasattr(self, "_sorgu_ozel_f"):
            if kod == "ozel":
                self._sorgu_ozel_f.pack(fill="x", padx=12, pady=(0, 8),
                                         after=self._sorgu_f1)
                for e in (self._sorgu_bas, self._sorgu_bit):
                    e.config(state="normal")
            else:
                self._sorgu_ozel_f.pack_forget()
        if calistirma:
            self.sorguyu_calistir()

    def _sorgu_tur_sec(self, tur, calistirma=True):
        self._sorgu_durum["tur"] = tur
        for et, b in self._sorgu_tur_dugmeleri.items():
            self._dugme_boya(b, et == tur)
        if calistirma:
            self.sorguyu_calistir()

    def _sorgu_gelismis_ac_kapa(self, zorla=None):
        """'Gelişmiş Filtreler' bölümünü aç/kapatır. zorla verilirse doğrudan
        o duruma geçer (örn. kayıtlı bir sorgu yüklenirken kategori/tutar
        filtresi doluysa otomatik açmak için)."""
        self._sorgu_gelismis_acik = (not self._sorgu_gelismis_acik
                                     if zorla is None else zorla)
        if self._sorgu_gelismis_acik:
            self._sorgu_gelismis_f.pack(fill="x", padx=12,
                                        after=self._sorgu_gelismis_satiri)
        else:
            self._sorgu_gelismis_f.pack_forget()
        self._sorgu_gelismis_buton_yenile()

    def _sorgu_gelismis_buton_yenile(self):
        """Düğme metnini günceller. Bölüm kapalıyken Kategoriler/Tutar
        filtrelerinden biri aktifse '•' ile hatırlatır — gizli kalan bir
        filtre kullanıcıyı 'neden sonuç eksik' diye şaşırtmasın."""
        if not hasattr(self, "_sorgu_gelismis_btn"):
            return
        aktif = bool(self._sorgu_durum.get("kategoriler")) or bool(
            self._sorgu_min.get().strip() or self._sorgu_max.get().strip())
        ok = "▴" if self._sorgu_gelismis_acik else "▾"
        etiket = f"Gelişmiş Filtreler {ok}"
        if aktif and not self._sorgu_gelismis_acik:
            etiket += "  • aktif"
        self._sorgu_gelismis_btn.config(
            text=etiket, fg=BLUE if aktif else MUTED,
            bg=SECIM if (aktif and not self._sorgu_gelismis_acik) else PANEL)

    def _takvim_ac(self, entry):
        """Verilen tarih entry'sinin altına TakvimPopup açar. Kullanıcı gün
        seçerse otomatik olarak 'Özel' aralığa geçer ve sorguyu çalıştırırız."""
        # 'Özel' seçili değilse önce ona geç ki kutular etkin olsun
        if self._sorgu_durum.get("aralik") != "ozel":
            self._sorgu_aralik_sec("ozel", calistirma=False)
        entry.config(state="normal")
        TakvimPopup(entry)

    def _sorgu_tum_kategoriler(self):
        """Tekil kategori listesi (Gelir/Gider ayrımı gözetilmeden), Türkçe
        sıralı. Sorgu kategori seçici bunları gösterir."""
        katlar = [r[0] for r in self.db.execute(
            "SELECT DISTINCT ad FROM kategoriler ORDER BY ad")]
        return sorted(set(katlar), key=tr_kucuk)

    def _sorgu_kategorileri_yenile(self):
        """Kategori chip'lerini ve '+ Ekle' düğmesini yeniden çizer. Seçili
        kategori listesi _sorgu_durum['kategoriler'] tek doğru kaynaktır."""
        if not hasattr(self, "_sorgu_kat_frame"):
            return
        # Silinen kategorileri seçim listesinden düş (kullanıcı Kayıtlar
        # sekmesinden kategoriyi silmiş olabilir)
        tumu = set(self._sorgu_tum_kategoriler())
        self._sorgu_durum["kategoriler"] = [
            k for k in self._sorgu_durum["kategoriler"] if k in tumu]

        for w in self._sorgu_kat_frame.winfo_children():
            w.destroy()
        self._sorgu_kat_chipleri.clear()
        for ad in self._sorgu_durum["kategoriler"]:
            self._sorgu_chip_ciz(ad)
        # + Ekle düğmesi: seçilmemiş kategorilerin açılır menüsünü açar
        self._sorgu_ekle_btn = YuvarlakButon(
            self._sorgu_kat_frame, text="＋ Ekle", command=self._sorgu_kat_menu_ac,
            bg=SURF2, fg=FG, activebackground=BLUE, activeforeground=BTN_FG,
            font=("Segoe UI", 9), padx=10, pady=3, border=SURF2)
        self._sorgu_ekle_btn.pack(side="left", padx=(0, 4), pady=2)
        # Seçim yoksa açıklayıcı ipucu göster
        if not self._sorgu_durum["kategoriler"]:
            tk.Label(self._sorgu_kat_frame,
                     text="(hiç kategori seçilmedi — tümü)",
                     bg=SURFACE, fg=MUTED,
                     font=("Segoe UI", 9, "italic")).pack(side="left", padx=(6, 0))

    def _sorgu_chip_ciz(self, ad):
        """Seçili kategoriyi 'ad ×' chip'i olarak paneline ekler."""
        chip = tk.Frame(self._sorgu_kat_frame, bg=BLUE)
        chip.pack(side="left", padx=(0, 4), pady=2)
        tk.Label(chip, text=ad, bg=BLUE, fg=BTN_FG,
                 font=("Segoe UI", 9, "bold"), padx=8, pady=2).pack(side="left")
        kaldir = tk.Label(chip, text="×", bg=BLUE, fg=BTN_FG,
                          font=("Segoe UI", 11, "bold"),
                          padx=6, pady=2, cursor="hand2")
        kaldir.pack(side="left")
        kaldir.bind("<Button-1>", lambda e, a=ad: self._sorgu_kategori_cikar(a))
        self._sorgu_kat_chipleri[ad] = chip

    def _sorgu_kat_menu_ac(self):
        """+ Ekle düğmesine tıklandığında henüz seçilmemiş kategorilerin
        açılır menüsünü gösterir."""
        secili = set(self._sorgu_durum["kategoriler"])
        aday = [ad for ad in self._sorgu_tum_kategoriler() if ad not in secili]
        if not aday:
            return
        menu = tk.Menu(self, tearoff=0, bg=SURFACE, fg=FG,
                       activebackground=BLUE, activeforeground=BTN_FG, font=FONT)
        for ad in aday:
            menu.add_command(label=ad,
                             command=lambda a=ad: self._sorgu_kategori_ekle(a))
        b = self._sorgu_ekle_btn
        menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def _sorgu_kategori_ekle(self, ad):
        """Seçime bir kategori ekler ve sorguyu yeniler. Test yardımcısı da
        aynı yolu kullanır; iki farklı iç yapıya çıkmasın diye tek noktadan."""
        if ad in self._sorgu_durum["kategoriler"]:
            return
        self._sorgu_durum["kategoriler"].append(ad)
        self._sorgu_kategorileri_yenile()
        self.sorguyu_calistir()

    def _sorgu_kategori_cikar(self, ad):
        try:
            self._sorgu_durum["kategoriler"].remove(ad)
        except ValueError:
            return
        self._sorgu_kategorileri_yenile()
        self.sorguyu_calistir()

    def _sorgu_sifirla(self):
        self._sorgu_durum = self._sorgu_varsayilan_durum()
        # Aralık son_12 (Özel değil) → _sorgu_ozel_f otomatik gizlenir
        self._sorgu_aralik_sec("son_12", calistirma=False)
        self._sorgu_tur_sec("Tümü", calistirma=False)
        for e in (self._sorgu_ara, self._sorgu_min, self._sorgu_max,
                  self._sorgu_bas, self._sorgu_bit):
            e.delete(0, "end")
        self._sorgu_kategorileri_yenile()
        self._sorgu_gelismis_ac_kapa(zorla=False)  # sıfırlamada bölüm de kapansın
        self.sorguyu_calistir()

    def _sorgu_durumu_topla(self):
        """Widget'lardaki güncel değerleri sözlüğe topla (kaydetmek/çalıştırmak için)."""
        d = dict(self._sorgu_durum)
        d["ara"] = self._sorgu_ara.get().strip()
        d["min"] = self._sorgu_min.get().strip()
        d["max"] = self._sorgu_max.get().strip()
        if d["aralik"] == "ozel":
            d["baslangic"] = self._sorgu_bas.get().strip()
            d["bitis"] = self._sorgu_bit.get().strip()
        # kategoriler zaten _sorgu_durum içinde; chip'ler onları yansıtıyor
        d["kategoriler"] = list(self._sorgu_durum.get("kategoriler", []))
        return d

    @staticmethod
    def _sorgu_aralik_tarih(kod, bugun=None, baslangic="", bitis=""):
        """Aralık kodunu (baslangic_iso, bitis_iso) çiftine çevirir. Boş = sınırsız."""
        bugun = bugun or date.today()
        if kod == "bu_ay":
            # Ayın SONUNA kadar: ileri tarihli kayıtlar (örn. ay sonuna yazılmış
            # kira) "Bu Ay" görünümünden düşmesin ("bugüne kadar" değil dönem filtresi)
            son = calendar.monthrange(bugun.year, bugun.month)[1]
            return (date(bugun.year, bugun.month, 1).isoformat(),
                    date(bugun.year, bugun.month, son).isoformat())
        if kod == "son_3":
            return (Cuzdan._ay_ekle(bugun, -3).isoformat(), bugun.isoformat())
        if kod == "son_6":
            return (Cuzdan._ay_ekle(bugun, -6).isoformat(), bugun.isoformat())
        if kod == "son_12":
            return (Cuzdan._ay_ekle(bugun, -12).isoformat(), bugun.isoformat())
        if kod == "bu_yil":
            # Aynı gerekçeyle yılın 31 Aralık'ına kadar
            return (date(bugun.year, 1, 1).isoformat(),
                    date(bugun.year, 12, 31).isoformat())
        if kod == "ozel":
            def cevir(m):
                try:
                    return datetime.strptime(m, "%d.%m.%Y").date().isoformat()
                except (ValueError, TypeError):
                    return ""
            return (cevir(baslangic), cevir(bitis))
        return ("", "")  # tumu

    @staticmethod
    def _ay_ekle(d, delta):
        """d'ye delta ay ekler (delta negatif olabilir); gün taşarsa ay sonuna kırpılır."""
        toplam = d.year * 12 + (d.month - 1) + delta
        yil, ay = divmod(toplam, 12)
        ay += 1
        # Ayın son gününü aşan bir gün varsa kırp (28/29/30/31)
        son = calendar.monthrange(yil, ay)[1]
        return date(yil, ay, min(d.day, son))

    def _sorgu_sql(self, d):
        """Sorgu sözlüğünden (id, tarih, tur, kategori, aciklama, tutar) döndüren
        parametreli SQL üretir."""
        sql = self._KAYIT_SECIM_SQL
        p = []
        bas, bit = self._sorgu_aralik_tarih(
            d["aralik"], baslangic=d.get("baslangic", ""), bitis=d.get("bitis", ""))
        if bas:
            sql += " AND tarih >= ?"
            p.append(bas)
        if bit:
            sql += " AND tarih <= ?"
            p.append(bit)
        if d["tur"] in ("Gelir", "Gider"):
            sql += " AND tur = ?"
            p.append(d["tur"])
        if d["kategoriler"]:
            isaretler = ",".join("?" * len(d["kategoriler"]))
            sql += f" AND kategori IN ({isaretler})"
            p += d["kategoriler"]
        ara = self._turkce_duzelt(d.get("ara", "").strip())
        sql, p = self._arama_kosulu_ekle(sql, p, ara)
        for anahtar, karsi in (("min", ">="), ("max", "<=")):
            sayi = tutar_coz(d.get(anahtar, ""))
            if sayi is not None:
                sql += f" AND tutar {karsi} ?"
                p.append(sayi)
        sql += " ORDER BY tarih DESC, id DESC"
        return sql, p

    def sorguyu_calistir(self):
        """Filtreleri çalıştırıp sonuç listesini ve özet kartlarını günceller."""
        if not hasattr(self, "_sorgu_liste"):
            return  # arayüz henüz kurulmamış
        d = self._sorgu_durumu_topla()
        self._sorgu_durum = d
        self._sorgu_gelismis_buton_yenile()
        sql, p = self._sorgu_sql(d)
        satirlar = self.db.execute(sql, p).fetchall()

        # Listeyi doldur
        self._sorgu_liste.delete(*self._sorgu_liste.get_children())
        toplam_gelir = toplam_gider = 0.0
        en_buyuk = 0.0
        for i, (kid, tarih, tur, kat, acik, tutar) in enumerate(satirlar, start=1):
            if tur == "Gelir":
                toplam_gelir += tutar
            else:
                toplam_gider += tutar
            en_buyuk = max(en_buyuk, tutar)
            isaret = "+" if tur == "Gelir" else "−"
            self._sorgu_liste.insert("", "end", iid=str(kid), values=(
                i, datetime.fromisoformat(tarih).strftime("%d.%m.%Y"),
                tur, kat, acik or "", f"{isaret}{para(tutar)}"),
                tags=("gelir" if tur == "Gelir" else "gider",))

        # Özet kartları — "Toplam" = filtre türüne göre net (Gelir-Gider),
        # yalnız tür Gelir/Gider seçiliyse tek yönlü mutlak toplam.
        if d["tur"] == "Gelir":
            net, renk = toplam_gelir, GREEN
        elif d["tur"] == "Gider":
            net, renk = toplam_gider, RED
        else:
            net = toplam_gelir - toplam_gider
            renk = GREEN if net >= 0 else RED
        self._sorgu_kart_toplam.config(text=para(net), fg=renk)

        # Aylık ortalama: aralığın kaç ayı kapsadığına göre
        bas, bit = self._sorgu_aralik_tarih(
            d["aralik"], baslangic=d.get("baslangic", ""), bitis=d.get("bitis", ""))
        ay_sayisi = self._sorgu_ay_sayisi(bas, bit, satirlar)
        ort = (abs(net) / ay_sayisi) if ay_sayisi else 0.0
        self._sorgu_kart_ort.config(text=para(ort))
        self._sorgu_kart_sayi.config(text=str(len(satirlar)))
        self._sorgu_kart_maks.config(text=para(en_buyuk) if satirlar else "0,00 ₺")

    @staticmethod
    def _sorgu_ay_sayisi(bas_iso, bit_iso, satirlar):
        """Aralığın kapsadığı ay sayısı (>=1). Aralık boşsa satırların uç
        tarihlerinden hesaplanır; onlar da yoksa 1. Bitişi geleceğe uzanan
        aralıklarda ("Bu Yıl" 31 Aralık'a kadar gider) uç bugüne kırpılır —
        yoksa aylık ortalama henüz yaşanmamış aylara bölünüp sulanıyordu."""
        try:
            if bas_iso and bit_iso:
                b = date.fromisoformat(bas_iso)
                e = date.fromisoformat(bit_iso)
            elif satirlar:
                tarihler = sorted(date.fromisoformat(r[1]) for r in satirlar)
                b, e = tarihler[0], tarihler[-1]
            else:
                return 1
        except ValueError:
            return 1
        bugun = date.today()
        if e > bugun:
            e = max(b, bugun)
        return max(1, (e.year - b.year) * 12 + (e.month - b.month) + 1)

    # ---- Sorgu: kaydetme / yükleme
    def _sorgulari_yukle(self):
        satir = self.db.execute(
            "SELECT deger FROM ayarlar WHERE anahtar='kayitli_sorgular'").fetchone()
        if not satir or not satir[0]:
            return {}
        import json
        try:
            veri = json.loads(satir[0])
            return veri if isinstance(veri, dict) else {}
        except (ValueError, TypeError):
            return {}

    def _sorgulari_kaydet(self, sorgular):
        import json
        self.db.execute("INSERT OR REPLACE INTO ayarlar (anahtar, deger) "
                        "VALUES ('kayitli_sorgular', ?)",
                        (json.dumps(sorgular, ensure_ascii=False),))
        self.db.commit()

    def _sorgu_kayitlilari_yenile(self):
        adlar = sorted(self._sorgulari_yukle().keys(), key=tr_kucuk)
        self._sorgu_kayitli.config(values=adlar)
        if not adlar:
            self._sorgu_kayitli.set("")

    def _sorgu_kaydet(self):
        from tkinter import simpledialog
        ad = simpledialog.askstring("Sorguyu Kaydet",
                                    "Bu sorguya ad ver:", parent=self)
        if not ad:
            return
        ad = ad.strip()
        if not ad:
            return
        sorgular = self._sorgulari_yukle()
        if ad in sorgular and not messagebox.askyesno(
                "Üzerine Yaz", f"'{ad}' adında bir sorgu zaten var. Üzerine yazılsın mı?"):
            return
        sorgular[ad] = self._sorgu_durumu_topla()
        self._sorgulari_kaydet(sorgular)
        self._sorgu_kayitlilari_yenile()
        self._sorgu_kayitli.set(ad)
        messagebox.showinfo("Kaydedildi", f"'{ad}' sorgusu kaydedildi.")

    def _sorgu_yukle(self):
        ad = self._sorgu_kayitli.get()
        if not ad:
            return
        d = self._sorgulari_yukle().get(ad)
        if not d:
            return
        # Durumu tazele, arayüzü yansıt
        varsayilan = self._sorgu_varsayilan_durum()
        varsayilan.update(d)
        self._sorgu_durum = varsayilan

        self._sorgu_aralik_sec(varsayilan["aralik"], calistirma=False)
        self._sorgu_tur_sec(varsayilan["tur"], calistirma=False)
        for e, v in ((self._sorgu_ara, varsayilan.get("ara", "")),
                     (self._sorgu_min, varsayilan.get("min", "")),
                     (self._sorgu_max, varsayilan.get("max", ""))):
            e.delete(0, "end")
            e.insert(0, v)
        for e, v in ((self._sorgu_bas, varsayilan.get("baslangic", "")),
                     (self._sorgu_bit, varsayilan.get("bitis", ""))):
            e.delete(0, "end")
            e.insert(0, v)
        # Özel satırın gösterme/gizleme'sini _sorgu_aralik_sec zaten yaptı
        # Kategori seçimi doğrudan _sorgu_durum'da; chip'leri yeniden çizelim
        self._sorgu_durum["kategoriler"] = list(varsayilan.get("kategoriler") or [])
        self._sorgu_kategorileri_yenile()
        # Kayıtlı sorguda kategori/tutar filtresi varsa bölümü aç — kullanıcı
        # yüklediği sorgunun neden bu sonuçları verdiğini görsün, gizli kalmasın
        gelismis_dolu = bool(self._sorgu_durum["kategoriler"]) or bool(
            varsayilan.get("min") or varsayilan.get("max"))
        if gelismis_dolu != self._sorgu_gelismis_acik:
            self._sorgu_gelismis_ac_kapa(zorla=gelismis_dolu)
        self.sorguyu_calistir()

    def _sorgu_sil(self):
        ad = self._sorgu_kayitli.get()
        if not ad:
            return
        if not messagebox.askyesno("Sorguyu Sil",
                                   f"'{ad}' kayıtlı sorgusu silinsin mi?"):
            return
        sorgular = self._sorgulari_yukle()
        sorgular.pop(ad, None)
        self._sorgulari_kaydet(sorgular)
        self._sorgu_kayitli.set("")
        self._sorgu_kayitlilari_yenile()

    def _sorgu_excel_aktar(self):
        """Sorgu sonucunu Excel'e aktarır — excel_aktar ile aynı biçim, ama
        seçim filtreli sorgu üzerinden çalışır."""
        d = self._sorgu_durumu_topla()
        sql, p = self._sorgu_sql(d)
        self._excel_yaz(self.db.execute(sql, p).fetchall(),
                        oneri_ad=f"sorgu_{date.today().strftime('%Y_%m_%d')}.xlsx")

    # ------------------------------------------------------------ Excel
    def excel_aktar(self):
        sql, p = self._filtreli_sorgu()
        self._excel_yaz(self.db.execute(sql, p).fetchall(),
                        oneri_ad=f"gelir_gider_{date.today().strftime('%Y_%m_%d')}.xlsx")

    def _excel_yaz(self, satirlar, oneri_ad):
        """Verilen kayıt satırlarını Excel'e yazar. Hem 'Kayıtlar' sekmesinin
        Excel aktarımı, hem de Sorgu sekmesinin Excel aktarımı bunu kullanır.

        Kayıtlar zaten belleğe alınmış olduğundan (satirlar), workbook'u
        oluşturup diske yazma işi veritabanına dokunmaz — bu yüzden arka
        plan iş parçacığında güvenle çalıştırılabilir. Büyük sorgularda bu
        işlem saniyeler sürebiliyordu ve arayüz o süre boyunca donuyordu."""
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font as XFont, PatternFill, Alignment
        except ImportError:
            messagebox.showerror("Eksik Bileşen", "Excel aktarımı için openpyxl gerekli.")
            return
        if not satirlar:
            messagebox.showinfo("Kayıt Yok", "Aktarılacak kayıt bulunamadı.")
            return
        if getattr(self, "_excel_isliyor", False):
            messagebox.showinfo("Meşgul", "Bir Excel aktarımı zaten sürüyor, lütfen bekleyin.")
            return
        dosya = filedialog.asksaveasfilename(
            defaultextension=".xlsx", filetypes=[("Excel Dosyası", "*.xlsx")],
            initialfile=oneri_ad)
        if not dosya:
            return

        self._excel_isliyor = True
        self.config(cursor="watch")
        sonuc_kuyrugu = queue.Queue()

        def isle():
            try:
                wb = Workbook()
                ws = wb.active
                ws.title = "Gelir Gider"
                basliklar = ["Tarih", "Tür", "Kategori", "Açıklama", "Tutar (₺)"]
                ws.append(basliklar)
                dolgu = PatternFill("solid", fgColor="4472C4")
                for hucre in ws[1]:
                    hucre.font = XFont(bold=True, color="FFFFFF")
                    hucre.fill = dolgu
                    hucre.alignment = Alignment(horizontal="center")

                gelir = gider = 0.0
                for _, tarih, tur, kat, acik, tutar in satirlar:
                    if tur == "Gelir":
                        gelir += tutar
                    else:
                        gider += tutar
                    ws.append([datetime.fromisoformat(tarih).strftime("%d.%m.%Y"),
                               tur, kat, excel_enjeksiyonundan_temizle(acik),
                               tutar if tur == "Gelir" else -tutar])

                ws.append([])
                for ad, deger in (("Toplam Gelir", gelir), ("Toplam Gider", gider),
                                  ("Bakiye", gelir - gider)):
                    ws.append(["", "", "", ad, deger])
                    ws[ws.max_row][3].font = XFont(bold=True)
                    ws[ws.max_row][4].font = XFont(bold=True)

                for kolon, gen in zip("ABCDE", (12, 10, 18, 40, 16)):
                    ws.column_dimensions[kolon].width = gen
                for satir in ws.iter_rows(min_row=2, min_col=5, max_col=5):
                    satir[0].number_format = '#,##0.00 "₺"'

                wb.save(dosya)
            except PermissionError:
                sonuc_kuyrugu.put((None, dosya, "izin"))
                return
            except Exception as e:
                sonuc_kuyrugu.put((None, dosya, str(e)))
                return
            sonuc_kuyrugu.put((len(satirlar), dosya, None))

        threading.Thread(target=isle, daemon=True).start()
        self.after(80, self._excel_kuyruk_yokla, sonuc_kuyrugu)

    def _excel_kuyruk_yokla(self, sonuc_kuyrugu):
        """isle() iş parçacığı bitince sonucu Queue'ya koyar; burada ana iş
        parçacığından yoklanır. Tk widget'ları yalnızca ana iş parçacığından
        güncellenebilir — arka plan thread'inden doğrudan self.after()
        çağırmak (önceki sürüm) Tkinter'ın resmen garanti ettiği bir kalıp
        değildi. Queue + after() ile yoklama, belgelerin önerdiği güvenli
        yöntemdir."""
        try:
            sayi, dosya, hata = sonuc_kuyrugu.get_nowait()
        except queue.Empty:
            self.after(80, self._excel_kuyruk_yokla, sonuc_kuyrugu)
            return
        self._excel_tamamlandi(sayi, dosya, hata)

    def _excel_tamamlandi(self, sayi, dosya, hata):
        self._excel_isliyor = False
        self.config(cursor="")
        if hata == "izin":
            messagebox.showerror("Kaydedilemedi",
                                 "Dosya açık görünüyor. Lütfen kapatıp tekrar deneyin.")
        elif hata:
            messagebox.showerror("Kaydedilemedi", f"Excel'e aktarılamadı:\n{hata}")
        else:
            messagebox.showinfo("Tamamlandı", f"{sayi} kayıt Excel'e aktarıldı:\n{dosya}")


def _tek_ornek_denetle():
    """Aynı anda tek Cüzdan penceresi olsun. Program zaten çalışıyorken tekrar
    açılırsa var olan pencereyi öne getirir ve False döner (çağıran çıkmalı);
    ilk örnekse True döner.

    Neden gerekli: her çift tıklama ayrı bir pencere VE ayrı bir veritabanı
    bağlantısı açıyordu; iki pencere aynı anda yazınca biri diğerinin
    değişikliğini eski haliyle görüp üzerine yazabilir.

    Windows'a özgü (adlandırılmış mutex + pencere arama). Başka platformda
    (geliştirme) ya da API çağrısı başarısız olursa denetim atlanır, True
    döner — kilit yüzünden uygulamanın hiç açılmaması en kötü sonuç olurdu.
    """
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        ERROR_ALREADY_EXISTS = 183
        # Sabit ad (AppId ruhunda), sürümden bağımsız: eski bir sürüm açıkken
        # yeni sürüm de ikinci pencere açmasın. Mutex tanıtıcısı bilerek
        # kapatılmaz — süreç bitince Windows serbest bırakır.
        kernel32.CreateMutexW(None, False, "Cuzdan_TekOrnek_7C4B1E92")
        if kernel32.GetLastError() != ERROR_ALREADY_EXISTS:
            return True  # ilk örnek
        # Zaten çalışan pencereyi bul ve öne getir (kullanıcı "açılmadı"
        # sanmasın). Simge durumundaysa geri yükle.
        pencere = user32.FindWindowW(None, PENCERE_BASLIGI)
        if pencere:
            user32.ShowWindow(pencere, 9)          # SW_RESTORE
            user32.SetForegroundWindow(pencere)
        return False
    except Exception:
        return True  # denetim kurulamadıysa uygulamayı engelleme


def _hata_logla(exc_type, exc_value, exc_tb, ek=""):
    """_callback_hatasi (mainloop içi) ve _baslangic_hatasi (mainloop öncesi)
    aynı hata.log yazma mantığını paylaşır."""
    import traceback
    metin = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    try:
        with open(os.path.join(veri_klasoru(), "hata.log"), "a", encoding="utf-8") as f:
            f.write(f"\n--- {datetime.now().isoformat(timespec='seconds')}{ek} ---\n{metin}")
    except Exception:
        pass


def _exc_ozet(exc_type, exc_value, sinir=300):
    """Kullanıcıya gösterilecek kısa hata özeti: 'TürAdı: mesaj'. Tam iz zaten
    hata.log'a yazıldığından burada yalnızca tanıya yetecek kısa bir özet
    yeterli — uzun/teknik İngilizce istisna mesajları messagebox'ı taşırmasın
    diye kırpılır."""
    ad = getattr(exc_type, "__name__", str(exc_type))
    mesaj = f"{ad}: {exc_value}"
    return mesaj if len(mesaj) <= sinir else mesaj[:sinir - 1] + "…"


def _baslangic_hatasi(exc_type, exc_value, exc_tb):
    """report_callback_exception yalnızca Tk mainloop'u başladıktan sonra
    devreye girer; pencere kurulurken (Cuzdan.__init__) çıkan bir hata
    windowed exe'de konsolsuz olduğundan sessizce kaybolurdu."""
    _hata_logla(exc_type, exc_value, exc_tb, " (başlangıç)")
    try:
        messagebox.showerror(
            "Başlatma hatası",
            "Uygulama başlatılamadı.\n"
            f"Ayrıntı %APPDATA%\\Cuzdan\\hata.log dosyasına kaydedildi.\n\n"
            f"Teknik ayrıntı: {_exc_ozet(exc_type, exc_value)}")
    except Exception:
        pass


# ==================================================================
# Kurtarma Modu — cuzdan.db bozuk/erişilemez olsa bile kullanıcı uygulamayı
# açıp verisini geri yükleyebilsin diye. Aşağıdaki fonksiyonlar Cuzdan
# sınıfına, temasına ya da herhangi bir DB bağlantısına BİLEREK bağımlı
# DEĞİLDİR — bozuk dosya yüzünden Cuzdan.__init__ hiç çalışamasa bile bu
# fonksiyonların çalışabilmesi gerekir.
# ==================================================================

def _db_saglik_kontrolu(yol):
    """Veritabanı dosyasının açılışta güvenle kullanılabilir olup olmadığını
    denetler. integrity_check DEĞİL quick_check kullanılır: açılışta yeterince
    güvenilir ve çok daha hızlıdır (integrity_check büyük dosyalarda saniyeler
    sürebilir, quick_check milisaniyeler).

    Dönüş: (tamam, gerekçe). Dosya hiç yoksa tamam=True döner — bu bir arıza
    değil, ilk kurulumdur; _semayi_kur zaten sıfırdan oluşturacaktır."""
    if not os.path.exists(yol):
        return True, "dosya yok (ilk kurulum)"
    if os.path.getsize(yol) == 0:
        return False, "dosya 0 bayt"
    try:
        test = sqlite3.connect(yol)
        try:
            sonuc = test.execute("PRAGMA quick_check").fetchone()
        finally:
            test.close()
    except sqlite3.Error as hata:
        return False, f"{type(hata).__name__}: {hata}"
    if not sonuc or sonuc[0] != "ok":
        return False, f"quick_check: {sonuc[0] if sonuc else 'sonuç yok'}"
    return True, "tamam"


def _bozuk_dosyayi_karantinaya_al(yol):
    """Bozuk veritabanı dosyasını SİLMEDEN yeniden adlandırıp karantinaya
    alır — kullanıcı isterse elle inceleyip veri kurtarabilir. Aynı dakika
    içinde birden fazla karantina denemesi olursa üzerine yazmaz."""
    damga = datetime.now().strftime("%Y%m%d-%H%M")
    taban = os.path.join(os.path.dirname(yol), f"cuzdan.bozuk.{damga}.db")
    hedef, sayac = taban, 1
    while os.path.exists(hedef):
        hedef = taban[:-3] + f".{sayac}.db"
        sayac += 1
    shutil.move(yol, hedef)
    return hedef


def _yedekleri_listele():
    """Yedekler klasöründeki 'cuzdan_YYYYMMDD_HHMMSS.db' dosyalarını en
    yeniden en eskiye sıralı (yol, zaman, boyut) üçlüleri olarak döndürür.
    Zaman önce dosya adından çözülür (mtime dosya kopyalanır/taşınırsa
    değişebilir ama ad sabit kalır); ad beklenen biçimde değilse mtime'a
    düşülür."""
    sonuc = []
    for yol in glob.glob(os.path.join(yedek_klasoru(), "cuzdan_*.db")):
        try:
            boy = os.path.getsize(yol)
        except OSError:
            continue
        ad = os.path.basename(yol)
        zaman = None
        govde = ad[len("cuzdan_"):-len(".db")] if ad.startswith("cuzdan_") else ""
        try:
            zaman = datetime.strptime(govde, "%Y%m%d_%H%M%S")
        except ValueError:
            zaman = datetime.fromtimestamp(os.path.getmtime(yol))
        sonuc.append((yol, zaman, boy))
    sonuc.sort(key=lambda t: t[1], reverse=True)
    return sonuc


def _kurtarma_modu_baslat(veri_yol, gerekce, karantina_yolu):
    """Bağımsız, minimal bir Tk penceresi açar. Cuzdan sınıfına, temasına
    ya da bir DB bağlantısına hiç dokunmaz — amaç, cuzdan.db bozuk olsa bile
    kullanıcının uygulamayı 'açıp' bir yedekten geri yükleyebilmesidir; bu
    pencere bozuk dosyanın kendisinden hiçbir şey okumaya çalışmaz.

    Dönüş: True  -> normal başlangıca devam edilebilir (yedek geri yüklendi
                     ya da kullanıcı boş veritabanıyla başlamayı seçti)
           False -> kullanıcı çıkmayı seçti, uygulama hiç açılmamalı."""
    devam = {"deger": False}

    BG, FG, MUTED, RED, BLUE, SURFACE = (
        "#1e1e2a", "#e6e6f0", "#9497ab", "#e3a0b5", "#6c8ee0", "#2a2a38")

    kok = tk.Tk()
    kok.title("Cüzdan — Kurtarma Modu")
    kok.geometry("620x460")
    kok.minsize(520, 380)
    kok.configure(bg=BG)

    tk.Label(kok, text="⚠ Veritabanı Açılamadı", bg=BG, fg=RED,
             font=("Segoe UI", 15, "bold")).pack(pady=(18, 4), padx=20, anchor="w")
    tk.Label(kok, text=f"Dosya: {veri_yol}\nGerekçe: {gerekce}",
             bg=BG, fg=MUTED, font=("Segoe UI", 9), justify="left"
             ).pack(padx=20, anchor="w")
    tk.Label(kok, bg=BG, fg=MUTED, font=("Segoe UI", 9), justify="left", wraplength=560,
             text=(f"Bozuk dosya silinmedi, karantinaya alındı:\n{karantina_yolu}"
                   if karantina_yolu else "Dosya bulunamadı.")
             ).pack(padx=20, pady=(4, 12), anchor="w")

    tk.Label(kok, text="Geri yüklenecek bir yedek seçin:", bg=BG, fg=FG,
             font=("Segoe UI", 10, "bold")).pack(padx=20, anchor="w")

    liste_cerceve = tk.Frame(kok, bg=BG)
    liste_cerceve.pack(fill="both", expand=True, padx=20, pady=(6, 10))
    liste = tk.Listbox(liste_cerceve, bg=SURFACE, fg=FG, font=("Segoe UI", 10),
                       selectbackground=BLUE, activestyle="none",
                       highlightthickness=0, relief="flat")
    sb = tk.Scrollbar(liste_cerceve, orient="vertical", command=liste.yview)
    liste.configure(yscrollcommand=sb.set)
    liste.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")

    yedekler = _yedekleri_listele()
    for yol, zaman, boy in yedekler:
        liste.insert("end", f"{zaman.strftime('%d.%m.%Y %H:%M:%S')}   "
                            f"({boy / 1024:.0f} KB)   {os.path.basename(yol)}")
    if yedekler:
        liste.selection_set(0)
    else:
        liste.insert("end", "(Hiç yedek bulunamadı)")
        liste.configure(state="disabled")

    durum = tk.Label(kok, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9),
                     justify="left", wraplength=560)
    durum.pack(padx=20, anchor="w")

    def geri_yukle():
        sec = liste.curselection()
        if not yedekler or not sec:
            durum.config(text="Önce bir yedek seçin.", fg=RED)
            return
        secili_yol = yedekler[sec[0]][0]
        try:
            test = sqlite3.connect(secili_yol)
            try:
                sonuc = test.execute("PRAGMA quick_check").fetchone()
            finally:
                test.close()
            if not sonuc or sonuc[0] != "ok":
                durum.config(text=f"Seçili yedek de bozuk görünüyor: {sonuc}", fg=RED)
                return
            shutil.copy(secili_yol, veri_yol)
        except Exception as hata:
            durum.config(text=f"Geri yüklenemedi: {type(hata).__name__}: {hata}", fg=RED)
            return
        devam["deger"] = True
        kok.destroy()

    def bos_basla():
        if not messagebox.askyesno(
                "Boş Veritabanıyla Başla",
                "Hiçbir yedek geri yüklenmeyecek, uygulama sıfırdan boş bir "
                "veritabanıyla açılacak. Emin misiniz?", parent=kok):
            return
        devam["deger"] = True
        kok.destroy()

    def cik():
        devam["deger"] = False
        kok.destroy()

    alt = tk.Frame(kok, bg=BG)
    alt.pack(fill="x", padx=20, pady=(0, 18))
    tk.Button(alt, text="Seçili Yedeği Geri Yükle", command=geri_yukle,
             bg=BLUE, fg="white", relief="flat", padx=12, pady=6
             ).pack(side="left")
    tk.Button(alt, text="Boş Veritabanıyla Başla", command=bos_basla,
             bg=SURFACE, fg=FG, relief="flat", padx=12, pady=6
             ).pack(side="left", padx=(8, 0))
    tk.Button(alt, text="Çık", command=cik,
             bg=SURFACE, fg=FG, relief="flat", padx=12, pady=6
             ).pack(side="right")

    kok.protocol("WM_DELETE_WINDOW", cik)
    kok.mainloop()
    return devam["deger"]


if __name__ == "__main__":
    sys.excepthook = _baslangic_hatasi
    if _tek_ornek_denetle():
        _veri_yol = veri_yolu()
        _tamam, _gerekce = _db_saglik_kontrolu(_veri_yol)
        _devam_edilebilir = True
        if not _tamam:
            _karantina = _bozuk_dosyayi_karantinaya_al(_veri_yol)
            try:
                with open(os.path.join(veri_klasoru(), "hata.log"),
                          "a", encoding="utf-8") as f:
                    f.write(f"{datetime.now().isoformat()} DB sağlık kontrolü "
                            f"başarısız: {_gerekce}. Karantinaya alındı: "
                            f"{_karantina}\n")
            except Exception:
                pass
            _devam_edilebilir = _kurtarma_modu_baslat(_veri_yol, _gerekce, _karantina)
        if _devam_edilebilir:
            app = Cuzdan()
            app.mainloop()
