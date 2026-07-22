# -*- coding: utf-8 -*-
"""Arayüz + veritabanı tümleşik testleri.

Gerçek bir Tk penceresi (gizli) ve geçici bir veritabanı ile çalışır; her test
kendi temiz %APPDATA%\\Cuzdan klasörünü alır. Ekranı olmayan bir ortamda
(başsız sunucu) testler atlanır.

Çalıştırmak için:  python -m unittest -v
"""

import os
import shutil
import tempfile
import unittest
from datetime import date

try:
    import tkinter as tk
    _kok = tk.Tk()
    _kok.destroy()
    EKRAN_VAR = True
except Exception:                                   # pragma: no cover
    EKRAN_VAR = False


@unittest.skipUnless(EKRAN_VAR, "Tk ekranı yok")
class ArayuzTest(unittest.TestCase):

    def setUp(self):
        self.gecici = tempfile.mkdtemp(prefix="cuzdan_test_")
        self.eski_appdata = os.environ.get("APPDATA")
        os.environ["APPDATA"] = self.gecici

        # Modal diyaloglar testi süresiz kilitler: gösterilenleri kaydedip geç
        import cuzdan as _c
        self.diyaloglar = []
        self._eski_mb = _c.messagebox
        test = self

        class SessizMesajKutusu:
            @staticmethod
            def showinfo(baslik, mesaj, **kw):
                test.diyaloglar.append(("info", baslik, mesaj))

            @staticmethod
            def showerror(baslik, mesaj, **kw):
                test.diyaloglar.append(("error", baslik, mesaj))

            @staticmethod
            def askyesno(baslik, mesaj, **kw):
                test.diyaloglar.append(("askyesno", baslik, mesaj))
                return True

        _c.messagebox = SessizMesajKutusu
        self.addCleanup(setattr, _c, "messagebox", self._eski_mb)

        from cuzdan import Cuzdan
        self.app = Cuzdan()
        self.app.withdraw()
        self.app.update_idletasks()
        self.bugun = date.today()
        self.tarih = self.bugun.strftime("%d.%m.%Y")

    def tearDown(self):
        try:
            self.app._kapat()
        except Exception:
            pass
        if self.eski_appdata is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = self.eski_appdata
        shutil.rmtree(self.gecici, ignore_errors=True)

    # -------------------------------------------------------------- yardımcılar
    def yaz(self, r, c, metin):
        self.app.hucre[(r, c)].config(text=metin)

    def satir_gir(self, r, tarih, tur, kat, acik, tutar):
        for c, deger in enumerate((tarih, tur, kat, acik, tutar), start=1):
            self.yaz(r, c, deger)
        self.app._satiri_kaydet(r)

    def kayitlar(self):
        return self.app.db.execute(
            "SELECT tarih, tur, kategori, aciklama, tutar FROM kayitlar "
            "ORDER BY id").fetchall()

    def bos_satir(self, sira=0):
        return self.app._veri_satir_sirasi[sira]

    # -------------------------------------------------------------- testler
    def test_binlik_ayiricili_tutar_dogru_kaydedilir(self):
        """1.0.0'da "12.500" girmek 12,50 ₺ kaydediyordu."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Kira", "temmuz kirası", "12.500")
        self.assertEqual(self.kayitlar()[0][4], 12500.0)
        self.assertNotIn(r, self.app._gecersiz_satirlar)

    def test_gecersiz_tarih_kaydi_silmez_isaretler(self):
        """1.0.0'da tarihi bozmak kaydı sessizce siliyordu."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Kira", "", "12.500")
        self.yaz(r, 1, "32/13/2026")
        self.app._satiri_kaydet(r)

        self.assertEqual(len(self.kayitlar()), 1, "kayıt silinmemeliydi")
        self.assertEqual(self.kayitlar()[0][4], 12500.0, "eski değer korunmalı")
        self.assertIn(r, self.app._gecersiz_satirlar)
        self.assertEqual(self.app.hucre[(r, 0)].cget("text"), "!")
        self.assertIn("⚠", self.app.durum_etiketi.cget("text"))

    def test_duzeltilince_isaret_kalkar(self):
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Kira", "", "12.500")
        self.yaz(r, 1, "hatalı")
        self.app._satiri_kaydet(r)
        self.yaz(r, 1, self.tarih)
        self.yaz(r, 5, "13.000,50")
        self.app._satiri_kaydet(r)

        self.assertEqual(self.kayitlar()[0][4], 13000.5)
        self.assertNotIn(r, self.app._gecersiz_satirlar)
        self.assertEqual(self.app.durum_etiketi.cget("text"), "")

    def test_bos_tutar_kaydi_silmez(self):
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Kira", "", "12.500")
        self.yaz(r, 5, "")
        self.app._satiri_kaydet(r)

        self.assertEqual(len(self.kayitlar()), 1)
        self.assertIn(r, self.app._gecersiz_satirlar)

    def test_acik_silme_ve_geri_alma(self):
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gelir", "Maaş", "", "85.000")
        self.assertEqual(self.kayitlar()[0][4], 85000.0)

        self.app._kaydi_sil(r, sor=False)
        self.assertEqual(len(self.kayitlar()), 0)

        self.app._geri_al()
        self.assertEqual(len(self.kayitlar()), 1)

    def test_ozet_kartlari(self):
        from cuzdan import para
        self.satir_gir(self.bos_satir(0), self.tarih, "Gider", "Kira", "", "13.000,50")
        self.satir_gir(self.bos_satir(1), self.tarih, "Gelir", "Maaş", "", "85.000")
        self.app.listele()

        self.assertEqual(self.app.l_gider.cget("text"), para(13000.5))
        self.assertEqual(self.app.l_gelir.cget("text"), para(85000.0))
        self.assertEqual(self.app.l_bakiye.cget("text"), para(85000.0 - 13000.5))

    def test_arama_tum_kayitlarda_calisir(self):
        """1.0.0'da arama yalnızca seçili ayı tarıyordu."""
        self.app.db.execute(
            "INSERT INTO kayitlar (tarih, tur, kategori, aciklama, tutar) "
            "VALUES ('2019-03-15', 'Gider', 'Market', 'eski peynir', 42.0)")
        self.app.db.commit()

        self.app.f_ara.insert(0, "peynir")
        self.app.listele()
        gorunen = [self.app.hucre[(r, 4)].cget("text")
                   for r in self.app._veri_satir_sirasi if self.app.satir_dbid.get(r)]
        self.assertIn("eski peynir", gorunen)
        self.assertIn("🔎", self.app.durum_etiketi.cget("text"))

        self.app.f_ara.delete(0, "end")
        self.app.listele()
        gorunen = [self.app.hucre[(r, 4)].cget("text")
                   for r in self.app._veri_satir_sirasi if self.app.satir_dbid.get(r)]
        self.assertNotIn("eski peynir", gorunen, "arama silinince ay filtresi dönmeli")

    def test_tum_yil_sekmesi(self):
        self.satir_gir(self.bos_satir(0), f"05.01.{self.bugun.year}",
                       "Gider", "Market", "", "100")
        self.satir_gir(self.bos_satir(1), f"05.12.{self.bugun.year}",
                       "Gider", "Market", "", "200")

        # Seçili ayın dışına kaydedilen satır için kullanıcı bilgilendirilmeli
        self.assertTrue(any(t == "info" for t, _, _ in self.diyaloglar),
                        "ay dışına kayıt bildirimi gösterilmeli")

        self.app._ay_sec(0)
        self.assertEqual(self.app.secili_ay, 0)
        gorunen = [r for r in self.app._veri_satir_sirasi if self.app.satir_dbid.get(r)]
        self.assertEqual(len(gorunen), 2, "Tüm Yıl iki ayı da göstermeli")
        self.assertEqual(self.app._varsayilan_tarih().year, self.bugun.year)

    def test_metin_onarimi_bir_kez_calisir(self):
        satir = self.app.db.execute(
            "SELECT deger FROM ayarlar WHERE anahtar='metin_onarim_surum'").fetchone()
        self.assertIsNotNone(satir, "göç bayrağı yazılmalı")

        # Bozuk metin ekleyip şemayı yeniden kur: bayrak yüzünden onarım
        # TEKRAR çalışmamalı (her açılışta tüm tabloyu taramanın önlenmesi)
        self.app.db.execute(
            "INSERT INTO kayitlar (tarih, tur, kategori, aciklama, tutar) "
            "VALUES ('2026-01-01', 'Gider', 'Market', 'Ulaþým', 5.0)")
        self.app.db.commit()
        self.app._semayi_kur()
        kalan = self.app.db.execute(
            "SELECT aciklama FROM kayitlar WHERE tutar=5.0").fetchone()[0]
        self.assertEqual(kalan, "Ulaþým")

    def test_tema_degisimi_arayuzu_bozmaz(self):
        self.satir_gir(self.bos_satir(), self.tarih, "Gelir", "Maaş", "", "85.000")
        eski_tema = self.app.tema
        self.app._tema_degistir()
        self.app.update_idletasks()

        self.assertNotEqual(self.app.tema, eski_tema)
        self.assertTrue(self.app.durum_etiketi.winfo_exists())
        self.assertTrue(self.app._veri_satir_sirasi)
        self.assertEqual(len(self.kayitlar()), 1)

    def test_kategori_buyuk_kucuk_harf_carpismasi(self):
        """SQLite UNIQUE case-sensitive: 'Market' varken 'market' eskiden
        listeye ikinci kez ekleniyordu."""
        mevcut = self.app._kategorileri_getir("Gider")
        onceki = len(mevcut)
        self.assertIn("Market", mevcut)

        self.app.kat_tur = "Gider"
        self.app.e_kat.insert(0, "market")
        self.app._kat_ekle()

        self.assertEqual(len(self.app._kategorileri_getir("Gider")), onceki,
                         "aynı ad küçük harfle yeniden eklenmemeli")
        self.assertTrue(any(t == "info" and "zaten" in m.lower()
                            for t, _, m in self.diyaloglar))

    def test_kategori_turkce_karakter_carpismasi(self):
        """'Ulaşım' varken 'ULAŞIM' da aynı sayılmalı (Türkçe küçük harf)."""
        onceki = len(self.app._kategorileri_getir("Gider"))
        self.app.kat_tur = "Gider"
        self.app.e_kat.insert(0, "ULAŞIM")
        self.app._kat_ekle()
        self.assertEqual(len(self.app._kategorileri_getir("Gider")), onceki)

    def test_arama_debounce(self):
        """Arama kutusuna hızlı basınca listele() hemen çalışmamalı;
        yalnızca son 250 ms'den sonra bir kez çağrılmalı."""
        import time
        self.satir_gir(self.bos_satir(), self.tarih, "Gider", "Market", "abc", "10")
        sayac = [0]
        eski_listele = self.app.listele
        self.app.listele = lambda: (sayac.__setitem__(0, sayac[0] + 1),
                                    eski_listele())[1]
        for harf in "abcd":
            self.app.f_ara.insert("end", harf)
            self.app._arama_bekleyip_listele()
        self.assertEqual(sayac[0], 0, "debounce aktifken hemen çalışmamalı")

        # Debounce beklemesini gerçek zamanla bitir; Tk'nin bekleyen tüm after
        # işlerini işlemesi için update() çağır (sonda kalan lambda olmasın)
        son = time.monotonic() + 0.5
        while time.monotonic() < son and sayac[0] == 0:
            self.app.update()
            time.sleep(0.02)
        self.assertEqual(sayac[0], 1, "debounce sonrası tam bir çağrı olmalı")

    def test_ctrl_a_ile_tum_kayitlari_sec(self):
        """Ctrl+A tüm veri satırlarını 'hepsi' kipinde seçmeli, Delete de
        onaydan sonra hepsini silmeli. Ctrl+Z tek adımda geri almalı."""
        for i in range(3):
            self.satir_gir(self.bos_satir(i), self.tarih, "Gider", "Market",
                           f"kayit {i}", "10")
        self.assertEqual(len(self.kayitlar()), 3)

        # 'hepsi' kipi
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hepsini_sec()
        self.assertEqual(self.app._secim_kipi, "hepsi")

        # Delete: onaydan sonra hepsi silinir
        self.diyaloglar.clear()
        self.app._secimi_temizle()
        self.assertEqual(len(self.kayitlar()), 0)
        self.assertTrue(any(t == "askyesno" for t, _, _ in self.diyaloglar),
                        "toplu silme onay istemeli")

        # Tek Ctrl+Z hepsini geri getirir
        self.app._geri_al()
        self.assertEqual(len(self.kayitlar()), 3)

    def test_kaydedilmeyen_temizlik_alakasiz_islemi_geri_almaz(self):
        """Hücreyi Delete ile temizlemek satırı geçersiz bırakırsa veritabanı
        değişmez; Ctrl+Z bu temizliği (görüntüyü) geri getirmeli, bir ÖNCEKİ
        alakasız işlemi geri almamalı."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "ekmek", "25")
        # Alakasız ikinci işlem: tutarı güncelle (geri alma yığınına girer)
        self.yaz(r, 5, "40")
        self.app._satiri_kaydet(r)
        self.assertEqual(self.kayitlar()[0][4], 40.0)

        # Tarih hücresini temizle: satır geçersiz kalır, veritabanı değişmez
        self.app._aktif_hucre_ayarla(r, 1)
        self.app._secimi_temizle()
        self.assertEqual(self.app.hucre[(r, 1)].cget("text"), "")
        self.assertIn(r, self.app._gecersiz_satirlar)
        self.assertEqual(self.kayitlar()[0][4], 40.0)

        # İlk Ctrl+Z: yalnızca görüntü tazelenir, tutar 40 KALMALI
        self.app._geri_al()
        self.assertEqual(self.kayitlar()[0][4], 40.0,
                         "Ctrl+Z alakasız güncellemeyi geri almamalı")
        self.assertEqual(self.app.hucre[(self.bos_satir(0), 1)].cget("text"),
                         self.tarih, "temizlenen hücre DB'deki haliyle dönmeli")

        # İkinci Ctrl+Z artık gerçekten tutar güncellemesini geri alır
        self.app._geri_al()
        self.assertEqual(self.kayitlar()[0][4], 25.0)

    def test_kayitli_satiri_bozan_duzenleme_ctrl_z(self):
        """Kayıtlı satırın tarihini 'hatalı' yapmak veritabanını değiştirmez;
        Ctrl+Z bu bozuk düzenlemeyi (görüntüyü) geri almalı, önceki alakasız
        tutar güncellemesini değil."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "", "25")
        self.yaz(r, 5, "40")
        self.app._satiri_kaydet(r)          # alakasız işlem (yığına girer)
        self.yaz(r, 1, "hatalı")
        self.app._satiri_kaydet(r)          # satırı bozan düzenleme

        self.app._geri_al()
        self.assertEqual(self.kayitlar()[0][4], 40.0,
                         "Ctrl+Z tutar güncellemesini geri almamalıydı")
        self.assertEqual(self.app.hucre[(self.bos_satir(0), 1)].cget("text"),
                         self.tarih, "bozuk tarih DB'deki haliyle dönmeli")
        self.app._geri_al()                 # şimdi sıra tutar güncellemesinde
        self.assertEqual(self.kayitlar()[0][4], 25.0)

    def test_gecersiz_yapistirma_sonrasi_ctrl_z(self):
        """Hiçbir satırı kaydedilemeyen yapıştırma bile bir geri alma adımı
        oluşturmalı — Ctrl+Z önceki alakasız işlemi geri almamalı."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "", "25")

        self.app.clipboard_clear()
        self.app.clipboard_append("bozuk-tarih\tGider\tMarket\t\t50")
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(1), 1)
        self.app._hucre_yapistir()
        self.assertEqual(len(self.kayitlar()), 1, "yapıştırılan kaydedilememeli")

        self.app._geri_al()
        self.assertEqual(len(self.kayitlar()), 1,
                         "Ctrl+Z ilk kaydı silmemeli (alakasız işlem)")

    def test_arama_tussuz_degisiklikte_de_tetiklenir(self):
        """Arama kutusuna tuş olayı üretmeden yazılan metin (fare ile
        yapıştırmanın eşdeğeri) de listeyi tazelemeli — tetikleyici artık
        KeyRelease değil StringVar izlemesi."""
        self.satir_gir(self.bos_satir(0), self.tarih, "Gider", "Market",
                       "ekmek", "25")
        self.satir_gir(self.bos_satir(1), self.tarih, "Gider", "Kira",
                       "temmuz", "100")

        self.app.f_ara.insert(0, "ekmek")   # KeyRelease üretmez
        self.assertIsNotNone(self.app._arama_isi,
                             "tuşsuz değişiklik debounce kurmalı")
        self.app.after_cancel(self.app._arama_isi)   # 250 ms bekleme yerine
        self.app._arama_simdi_listele()              # hemen çalıştır

        gorunen = [rr for rr in self.app._veri_satir_sirasi
                   if self.app.satir_dbid.get(rr) is not None]
        self.assertEqual(len(gorunen), 1, "yalnızca 'ekmek' kaydı kalmalı")

    def test_ctrl_c_satir_kipinde_tum_satiri_kopyalar(self):
        """Satır numarasına tıklayıp Ctrl+C: tüm satır sekmeli kopyalanmalı,
        tur hücresindeki görsel ok (▾) panoya taşınmamalı."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "ekmek", "25")
        self.app._aktif_hucre_ayarla(r, 1, kip="satir")
        self.app._hucre_kopyala()
        self.assertEqual(self.app.clipboard_get().split("\t"),
                         [self.tarih, "Gider", "Market", "ekmek", "−25,00 ₺"])

    def test_ctrl_c_hepsi_kipinde_bos_satirlari_atlar(self):
        """Ctrl+A + Ctrl+C: tüm kayıtlar kopyalanır, ızgara sonundaki boş
        dolgu satırları panoya girmez; çıktı yapıştırmayla geri okunabilir."""
        for i in range(2):
            self.satir_gir(self.bos_satir(i), self.tarih, "Gider", "Market",
                           f"kayit {i}", "10")
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hepsini_sec()
        self.app._hucre_kopyala()
        satirlar = self.app.clipboard_get().splitlines()
        self.assertEqual(len(satirlar), 2)
        for s in satirlar:
            self.assertEqual(len(s.split("\t")), 5)

    def test_yedek_disa_aktarma(self):
        """⬇ Dışa Aktar: güncel veritabanının kayıtlarını içeren geçerli bir
        kopya kullanıcının seçtiği yola yazılmalı."""
        import cuzdan as _c
        import sqlite3
        self.satir_gir(self.bos_satir(), self.tarih, "Gider", "Market",
                       "ekmek", "25")

        hedef = os.path.join(self.gecici, "disa.db")
        eski_fd = _c.filedialog

        class SahteDosyaDiyalogu:
            @staticmethod
            def asksaveasfilename(**kw):
                return hedef

        _c.filedialog = SahteDosyaDiyalogu
        try:
            self.app._yedek_disa_aktar()
        finally:
            _c.filedialog = eski_fd

        self.assertTrue(os.path.exists(hedef), "yedek dosyası oluşmalı")
        kopya = sqlite3.connect(hedef)
        try:
            n = kopya.execute("SELECT COUNT(*) FROM kayitlar").fetchone()[0]
        finally:
            kopya.close()
        self.assertEqual(n, 1, "kopya güncel kaydı içermeli")

    def test_geri_yukleme_geri_alma_gecmisini_temizler(self):
        """Yedekten geri yükleme sonrası Ctrl+Z, ESKİ veritabanına ait
        işlemleri yeni dosyaya uygulamamalı — geçmiş temizlenmeli."""
        import cuzdan as _c
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "", "25")
        self.assertTrue(self.app._geri_al_yigini,
                        "kayıt geri alma yığınına girmeli")

        # Mevcut veritabanının kopyası 'yedek dosyası' rolünde
        self.app.db.commit()
        yedek = os.path.join(self.gecici, "yedek.db")
        shutil.copy(_c.veri_yolu(), yedek)

        eski_fd = _c.filedialog

        class SahteDosyaDiyalogu:
            @staticmethod
            def askopenfilename(**kw):
                return yedek

        _c.filedialog = SahteDosyaDiyalogu
        try:
            self.app._geri_yukle()   # onay diyalogları setUp'ta Evet döndürür
        finally:
            _c.filedialog = eski_fd

        self.assertEqual(self.app._geri_al_yigini, [],
                         "geri yükleme geçmişi temizlemeli")
        self.app._geri_al()          # boş yığın: hiçbir şeyi bozmamalı
        self.assertEqual(len(self.kayitlar()), 1)
        self.assertEqual(self.kayitlar()[0][4], 25.0)

    def test_arama_temizle_dugmesi(self):
        """✕ düğmesi aramayı boşaltır ve liste ay kapsamına döner."""
        self.satir_gir(self.bos_satir(0), self.tarih, "Gider", "Market",
                       "ekmek", "25")
        self.app.f_ara_var.set("ekmek")
        if self.app._arama_isi:
            self.app.after_cancel(self.app._arama_isi)
        self.app._arama_simdi_listele()

        self.app.f_ara_temizle._komut()          # ✕'e tıklamayla aynı
        self.assertEqual(self.app.f_ara.get(), "")

    def test_ctrl_f_aramaya_odaklanir(self):
        """Ctrl+F Kayıtlar sekmesine geçip arama kutusuna odaklanmalı. Gizli
        (withdraw) pencerede gerçek odak yerleşmediğinden pencere kısa süre
        gösterilerek odak doğrulanır."""
        import cuzdan as _c
        self.app._ust_sekme_sec(self.app._tab_sorgu)   # başka sekmedeyken
        self.app.deiconify()
        self.app.update()
        self.app._aramaya_odaklan()
        self.app.update()
        # Kayıtlar sekmesi öne gelmeli (deterministik gözlemlenebilir etki)
        self.assertEqual(
            self.app.ust_sekmeleri[self.app._tab_kayit].cget("bg"), _c.BLUE)
        # Odak arama kutusunda olmalı
        self.assertIs(self.app.focus_get(), self.app.f_ara)
        self.app.withdraw()

    def test_yinele_ekleme_ve_silme(self):
        """Ctrl+Y: geri alınan ekleme/güncelleme/silme yeniden uygulanmalı."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "ekmek", "25")
        self.assertEqual(len(self.kayitlar()), 1)

        self.app._geri_al()                       # ekleme geri alındı
        self.assertEqual(len(self.kayitlar()), 0)
        self.app._yinele()                        # yeniden eklendi
        self.assertEqual(len(self.kayitlar()), 1)
        self.assertEqual(self.kayitlar()[0][4], 25.0)

        # Güncelleme de yinelemeli
        r = self.bos_satir(0)
        self.yaz(r, 5, "40")
        self.app._satiri_kaydet(r)
        self.assertEqual(self.kayitlar()[0][4], 40.0)
        self.app._geri_al()
        self.assertEqual(self.kayitlar()[0][4], 25.0)
        self.app._yinele()
        self.assertEqual(self.kayitlar()[0][4], 40.0)

    def test_yeni_islem_yinele_yigosunu_temizler(self):
        """Geri al → yeni işlem yap → Ctrl+Y artık bir şey yapmamalı
        (yinele geçmişi geçersizleşir; kopuk redo veri bozar)."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "ekmek", "25")
        self.app._geri_al()                       # kayıt gitti, redo'ya kondu
        self.assertEqual(len(self.kayitlar()), 0)

        # Yeni ve alakasız bir kayıt: redo yığınını temizlemeli
        self.satir_gir(self.bos_satir(0), self.tarih, "Gelir", "Maaş", "", "100")
        self.assertEqual(len(self.kayitlar()), 1)
        self.app._yinele()                        # no-op olmalı
        self.assertEqual(len(self.kayitlar()), 1,
                         "kopuk Ctrl+Y eski kaydı geri getirmemeli")
        self.assertEqual(self.kayitlar()[0][2], "Maaş")

    def test_cok_satirli_yapistirma(self):
        """Excel'den kopyalanmış 3×5 blok aktif hücreden başlayıp yerleşmeli,
        tümü tek geri alma grubu olmalı."""
        blok = "\r\n".join([
            f"{self.tarih}\tGider\tMarket\tekmek\t25",
            f"{self.tarih}\tGider\tKira\ttemmuz\t12.500",
            f"{self.tarih}\tGelir\tMaaş\t\t85.000,50",
        ])
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()

        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        k = self.kayitlar()
        self.assertEqual(len(k), 3, k)
        self.assertEqual(k[0][4], 25.0)
        self.assertEqual(k[1][4], 12500.0, "binlik ayırıcı doğru yorumlanmalı")
        self.assertEqual(k[2][4], 85000.5)

        # Tek Ctrl+Z tüm bloğu geri alır
        self.app._geri_al()
        self.assertEqual(len(self.kayitlar()), 0)

    def test_yapistirma_gecersiz_hucreyi_atlar(self):
        """Blokta geçersiz bir tur ("Randıman") olsa bile diğerleri kaydedilir."""
        blok = f"{self.tarih}\tRandıman\tMarket\t\t50"
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        # Geçersiz tür kaydedilmez, satır işaretli kalır
        self.assertEqual(len(self.kayitlar()), 0)
        self.assertIn(self.bos_satir(0), self.app._gecersiz_satirlar)

    def test_kategori_sag_tik_menusu(self):
        """Sağ tık menüsü var, Düzenle komutuyla yeniden adlandırmayı çağırıyor
        ve sağ tık önce üzerine gelinen kategoriyi seçiyor."""
        self.assertTrue(hasattr(self.app, "_kat_menusu"))
        # Menü içeriği: Düzenle + ayraç + Sil
        etiketler = []
        for i in range(self.app._kat_menusu.index("end") + 1):
            try:
                etiketler.append(self.app._kat_menusu.entrycget(i, "label"))
            except tk.TclError:
                etiketler.append(None)  # ayraç
        self.assertIn("✎ Düzenle", etiketler)
        self.assertIn("🗑 Sil", etiketler)

        # _kat_sag_tik önce seçmeli: identify_row hazır olmadan çağıralım
        self.app.kat_tur = "Gider"
        # Menü fiilen açılmadan seçim davranışını test et — identify_row
        # koordinatı boş dönerse hiçbir şey olmasın
        class BosOlay:
            y = 999999
            x_root = y_root = 0
        onceki = self.app.kat_liste.selection()
        self.app._kat_sag_tik(BosOlay)
        self.assertEqual(self.app.kat_liste.selection(), onceki,
                         "boş alana sağ tık seçimi bozmamalı")

    def test_kategori_yeniden_adlandirma(self):
        """Kategori yeniden adlandırıldığında o kategoriyi kullanan tüm
        kayıtlar da yeni ada taşınır."""
        self.satir_gir(self.bos_satir(0), self.tarih, "Gider", "Market",
                       "peynir", "50")
        self.satir_gir(self.bos_satir(1), self.tarih, "Gider", "Market",
                       "ekmek", "25")
        self.app.kat_tur = "Gider"
        self.app.kat_liste.selection_set("Market")

        # simpledialog'u yakala: kullanıcı "Bakkal" yazmış gibi
        import cuzdan as _c
        _c.simpledialog.askstring = lambda *a, **kw: "Bakkal"
        try:
            self.app._kat_duzenle()
        finally:
            del _c.simpledialog.askstring

        katlar = self.app._kategorileri_getir("Gider")
        self.assertIn("Bakkal", katlar)
        self.assertNotIn("Market", katlar)
        # Mevcut kayıtlar da taşınmalı
        for _, _, kat, _, _ in self.kayitlar():
            self.assertEqual(kat, "Bakkal")

    def test_yeniden_adlandirma_cakismayi_engeller(self):
        """Var olan başka bir kategori adına dönüştürme reddedilmeli."""
        self.app.kat_tur = "Gider"
        self.app.kat_liste.selection_set("Market")
        import cuzdan as _c
        _c.simpledialog.askstring = lambda *a, **kw: "kira"  # 'Kira' zaten var
        try:
            self.app._kat_duzenle()
        finally:
            del _c.simpledialog.askstring
        katlar = self.app._kategorileri_getir("Gider")
        self.assertIn("Market", katlar, "çakışma olursa eski ad korunmalı")

    def test_tur_ve_kategori_acilir_okla_gosterilir(self):
        """Bu iki sütunun hücreleri metnin sağında ▾ ile görünür — kullanıcı
        Combobox olduğunu ilk bakışta görsün. Ok görsel; kaydedilen değer
        yalnızca 'Gider' olarak kalır."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "", "50")
        # tür sütunu (2), kategori sütunu (3): ▾ eki içermeli
        self.assertTrue(self.app.hucre[(r, 2)].cget("text").endswith("▾"),
                        self.app.hucre[(r, 2)].cget("text"))
        self.assertTrue(self.app.hucre[(r, 3)].cget("text").endswith("▾"),
                        self.app.hucre[(r, 3)].cget("text"))
        # veritabanı hâlâ ok'suz değer barındırıyor
        self.assertEqual(self.kayitlar()[0][1], "Gider")
        self.assertEqual(self.kayitlar()[0][2], "Market")
        # _satir_degerleri de ok'suz geri okuyor
        degerler = self.app._satir_degerleri(r)
        self.assertEqual(degerler[1], "Gider")
        self.assertEqual(degerler[2], "Market")
        # Tarih/Açıklama/Tutar hücrelerinde ok YOK
        self.assertNotIn("▾", self.app.hucre[(r, 1)].cget("text"))
        self.assertNotIn("▾", self.app.hucre[(r, 5)].cget("text"))

    def test_tutar_editorden_cikinca_lira_ile_bicimlensin(self):
        """Satır eksik olsa bile tutar hücresi editörden çıkınca "1.500,00 ₺"
        biçiminde görünmeli — kullanıcı sayının tanındığını hemen görsün."""
        from cuzdan import para
        r = self.bos_satir()
        # Yalnızca tutar hücresini doldur (tarih/tür/kat/aciklama boş)
        self.app._hucre_ac(r, 5)
        self.app._aktif_ed["widget"].insert(0, "1500")
        self.app._editoru_bitir()
        self.assertEqual(self.app.hucre[(r, 5)].cget("text"), para(1500.0),
                         "editör kapandığında tutar hemen ₺ ile biçimlenmeli")
        # Satır eksik olduğu için veritabanına yazılmamalı ve "kaydedilmedi"
        # olarak işaretlenmemeli (yeni boş satır, eksik alanlar olağan)
        self.assertEqual(len(self.kayitlar()), 0)
        self.assertNotIn(r, self.app._gecersiz_satirlar)

    def test_sag_tik_secili_olmayan_ogeye_menu_acmaz(self):
        """Sağ tık, henüz seçili olmayan kategoriye gelirse yalnızca seçer;
        menüyü açmaz. İkinci sağ tıkta (öğe artık seçili) menü açılır."""
        self.app.kat_tur = "Gider"
        # 'Market' seçili değilken sağ tıkla — seçim değişmeli ama menü
        # açılmamalı. Menünün açılıp açılmadığını doğrudan yakalamak zor;
        # bunun yerine _kat_sag_tik akışının erken döndüğünü,
        # tk_popup çağrılmadığını doğrulayalım.
        acilan = []
        eski_popup = self.app._kat_menusu.tk_popup
        self.app._kat_menusu.tk_popup = lambda *a, **kw: acilan.append(a)

        # Market'e sağ tıkla — koordinatı gerçekten öğeye denk gelen bir
        # olay üretmek için identify_row'u yamayalım
        eski_identify = self.app.kat_liste.identify_row
        self.app.kat_liste.identify_row = lambda y: "Market"
        try:
            class Olay:
                x_root = y_root = 100
                y = 10
            # Market seçili değilken: menü açılmamalı, seçim ise değişmeli
            self.app.kat_liste.selection_remove(*self.app.kat_liste.selection())
            self.app._kat_sag_tik(Olay)
            self.assertEqual(acilan, [], "seçili olmayan öğede menü açılmamalı")
            self.assertEqual(self.app.kat_liste.selection(), ("Market",))
            # Şimdi seçili: menü AÇILMALI
            self.app._kat_sag_tik(Olay)
            self.assertEqual(len(acilan), 1, "seçili öğede menü açılmalı")
        finally:
            self.app.kat_liste.identify_row = eski_identify
            self.app._kat_menusu.tk_popup = eski_popup

    # ------------------------------------------------------------ Sorgu sekmesi
    def _sorgu_kur(self):
        """Farklı aylara birkaç kayıt ekler ki tarih aralığı testleri anlamlı olsun.
        Test yardımcıları arayüz üzerinden değil, doğrudan DB'ye yazar — çünkü
        bos_satir(0) her seferinde aynı satırı döndürüp üst üste yazacaktı."""
        bugun = self.bugun
        for ay_geri, tur, kat, tutar in (
                (0, "Gelir", "Maaş",   85000),
                (1, "Gelir", "Maaş",   85000),
                (2, "Gelir", "Maaş",   85000),
                (6, "Gelir", "Maaş",   80000),
                (13, "Gelir", "Maaş",  75000),   # aralık dışında (13 ay geri)
                (0, "Gider", "Kira",   12500),
                (0, "Gider", "Market", 2500),
                (1, "Gider", "Market", 3000),
        ):
            t = self.app._ay_ekle(bugun, -ay_geri).isoformat()
            self.app.db.execute(
                "INSERT INTO kayitlar (tarih, tur, kategori, aciklama, tutar) "
                "VALUES (?, ?, ?, ?, ?)", (t, tur, kat, "", float(tutar)))
        self.app.db.commit()

    def test_sorgu_son_12_ay_maas(self):
        """En bilindik senaryo: son 12 ay maaş toplamı — 4 kayıt, 335.000 ₺."""
        from cuzdan import para
        self._sorgu_kur()
        self.app._ust_sekme_sec(self.app._tab_sorgu)   # sekmeye geç, çalıştır
        # Varsayılan aralık zaten son_12. Türü Gelir, kategoriyi Maaş yap.
        self.app._sorgu_tur_sec("Gelir", calistirma=False)
        self.app._sorgu_kategori_ekle("Maaş")
        self.app.sorguyu_calistir()

        self.assertEqual(self.app._sorgu_kart_sayi.cget("text"), "4",
                         "13 ay öncekini almamalı")
        self.assertEqual(self.app._sorgu_kart_toplam.cget("text"), para(335000.0))

    def test_sorgu_tutar_araligi_filtreler(self):
        """Tutar ≥ 10.000 → yalnızca kira ve maaşlar; küçük marketler dışarıda."""
        self._sorgu_kur()
        self.app._ust_sekme_sec(self.app._tab_sorgu)
        self.app._sorgu_min.insert(0, "10.000")
        self.app.sorguyu_calistir()
        # 4 maaş (12 ay içinde) + 1 kira; küçük marketler (2500, 3000) elenir
        self.assertEqual(self.app._sorgu_kart_sayi.cget("text"), "5")

    def test_sorgu_ozel_tarih_araligi(self):
        """Özel aralık: sadece bu ayı kapsayacak dar bir pencere."""
        self._sorgu_kur()
        bu_ay_bas = self.bugun.replace(day=1).strftime("%d.%m.%Y")
        bugun_str = self.bugun.strftime("%d.%m.%Y")

        self.app._ust_sekme_sec(self.app._tab_sorgu)
        self.app._sorgu_aralik_sec("ozel", calistirma=False)
        self.app._sorgu_bas.delete(0, "end"); self.app._sorgu_bas.insert(0, bu_ay_bas)
        self.app._sorgu_bit.delete(0, "end"); self.app._sorgu_bit.insert(0, bugun_str)
        self.app.sorguyu_calistir()
        # Bu ay: 1 maaş + 1 kira + 1 market
        self.assertEqual(self.app._sorgu_kart_sayi.cget("text"), "3")

    def test_sorgu_kaydet_yukle_sil(self):
        """Kaydedilmiş sorguyu geri yükleyince filtreler ve sonuç geri gelir."""
        self._sorgu_kur()
        self.app._ust_sekme_sec(self.app._tab_sorgu)
        self.app._sorgu_tur_sec("Gelir", calistirma=False)
        self.app._sorgu_kategori_ekle("Maaş")
        self.app.sorguyu_calistir()
        sayi_beklenen = self.app._sorgu_kart_sayi.cget("text")

        # simpledialog'u yakala: "Aylık Maaş" adında sorgu kaydet
        import cuzdan as _c
        _c.simpledialog.askstring = lambda *a, **kw: "Aylık Maaş"
        try:
            self.app._sorgu_kaydet()
        finally:
            del _c.simpledialog.askstring

        self.assertIn("Aylık Maaş", self.app._sorgulari_yukle())
        self.assertIn("Aylık Maaş", list(self.app._sorgu_kayitli.cget("values")))

        # Sıfırla, sonra yükle → sayı aynı olmalı
        self.app._sorgu_sifirla()
        self.app._sorgu_kayitli.set("Aylık Maaş")
        self.app._sorgu_yukle()
        self.assertEqual(self.app._sorgu_kart_sayi.cget("text"), sayi_beklenen)
        self.assertEqual(self.app._sorgu_durum["tur"], "Gelir")
        self.assertIn("Maaş", self.app._sorgu_durum["kategoriler"])

        # Sil
        self.app._sorgu_sil()
        self.assertNotIn("Aylık Maaş", self.app._sorgulari_yukle())

    def test_sorgu_kategori_listesi_yeni_ekleyince_tazelenir(self):
        """Kayıtlar sekmesinde kategori eklenince Sorgu ekranındaki onay kutuları
        listesi de güncellenir — kullanıcı iki yerde ayrı ayrı yönetmesin."""
        self.app.kat_tur = "Gelir"
        self.app.e_kat.insert(0, "Danışmanlık")
        self.app._kat_ekle()
        self.assertIn("Danışmanlık", self.app._sorgu_tum_kategoriler())

    def test_takvim_gun_secince_entry_dolar(self):
        """TakvimPopup: bir güne tıklamak entry'yi GG.AA.YYYY biçiminde
        doldurur, popup kapanır ve aralık 'Özel'e geçer."""
        from cuzdan import TakvimPopup
        from datetime import date
        self.app._ust_sekme_sec(self.app._tab_sorgu)
        # 'Özel' seçili değilken 📅 açılırsa otomatik geçmeli — sadeliği için
        # takvimi doğrudan test ediyoruz; entry devre dışı olabilir, açalım
        self.app._sorgu_bas.config(state="normal")
        pop = TakvimPopup(self.app._sorgu_bas)
        self.app.update_idletasks()
        # 15'ini seç (her ayın var)
        pop._gun_sec(date(pop._yil, pop._ay, 15))
        beklenen = date(pop._yil, pop._ay, 15).strftime("%d.%m.%Y")
        self.assertEqual(self.app._sorgu_bas.get(), beklenen)
        self.assertFalse(pop.winfo_exists(), "gün seçilince popup kapanmalı")

    def test_takvim_ay_kaydirma(self):
        """◀ / ▶ ile ay değiştirilir; sınırda yıl da değişir."""
        from cuzdan import TakvimPopup
        self.app._ust_sekme_sec(self.app._tab_sorgu)
        self.app._sorgu_bas.config(state="normal")
        self.app._sorgu_bas.delete(0, "end"); self.app._sorgu_bas.insert(0, "15.06.2026")
        pop = TakvimPopup(self.app._sorgu_bas)
        self.assertEqual((pop._yil, pop._ay), (2026, 6))
        pop._ay_kaydir(-8)          # Ekim 2025
        self.assertEqual((pop._yil, pop._ay), (2025, 10))
        pop._ay_kaydir(5)           # Mart 2026
        self.assertEqual((pop._yil, pop._ay), (2026, 3))
        pop.destroy()

    def test_takvim_tekli_yeni_acilinca_eski_kapanir(self):
        """Kullanıcı birden çok kez 📅'e tıklarsa ya da başlangıçtan bitiş
        kutusuna geçerse yalnızca son popup açık kalır — pencere yığılmasın."""
        from cuzdan import TakvimPopup
        self.app._ust_sekme_sec(self.app._tab_sorgu)
        self.app._sorgu_aralik_sec("ozel")
        p1 = TakvimPopup(self.app._sorgu_bas)
        self.app.update_idletasks()
        p2 = TakvimPopup(self.app._sorgu_bit)
        self.app.update_idletasks()
        self.assertFalse(p1.winfo_exists(), "yeni popup önceki popup'ı kapatmalı")
        self.assertTrue(p2.winfo_exists())
        p2.destroy()
        self.assertIsNone(TakvimPopup._aktif)

    def test_takvim_ustuste_tiklamayla_cogalmaz(self):
        """Aynı 📅'e üst üste tıklamak yeni pencereler açmasın."""
        from cuzdan import TakvimPopup
        self.app._ust_sekme_sec(self.app._tab_sorgu)
        self.app._sorgu_aralik_sec("ozel")
        popuplar = []
        for _ in range(10):
            popuplar.append(TakvimPopup(self.app._sorgu_bas))
            self.app.update_idletasks()
        # Yalnızca en sonuncusu ayakta olmalı
        yasayan = [p for p in popuplar if p.winfo_exists()]
        self.assertEqual(len(yasayan), 1)
        self.assertIs(yasayan[0], popuplar[-1])
        yasayan[0].destroy()

    def test_ozel_tarih_satiri_kosullu_gorunur(self):
        """Özel tarih kutuları YALNIZCA 'Özel' seçildiğinde ekranda görünsün —
        diğer aralık düğmelerinde arayüz sade kalır."""
        # withdraw() edilmiş pencerede winfo_ismapped 0 döner; widget'ın
        # pack/grid yönetimi altında olup olmadığını winfo_manager söyler.
        self.app._ust_sekme_sec(self.app._tab_sorgu)
        self.app._sorgu_aralik_sec("son_12")
        self.assertEqual(self.app._sorgu_ozel_f.winfo_manager(), "",
                         "son_12 seçiliyken tarih kutuları pack edilmemeli")
        self.app._sorgu_aralik_sec("ozel")
        self.assertEqual(self.app._sorgu_ozel_f.winfo_manager(), "pack",
                         "Özel seçilince pack edilmeli")
        self.app._sorgu_aralik_sec("bu_yil")
        self.assertEqual(self.app._sorgu_ozel_f.winfo_manager(), "",
                         "Özel'den çıkınca yine kaldırılmalı")

    def test_diger_sekmeler_cizilir(self):
        self.satir_gir(self.bos_satir(), self.tarih, "Gelir", "Maaş", "", "85.000")
        self.app.yil_ozet_ciz()     # hata fırlatmamalı
        self.app.grafik_ciz()
        self.assertIn(str(self.bugun.year), self.app.yil_ozet_baslik.cget("text"))

    def test_grafik_kategori_kipi(self):
        """Grafik 'Gider Dağılımı' kipinde kategori bazlı toplamları çizmeli.
        Kip seçimi hatasız çalışmalı ve doğru kategori toplamını sorgulamalı."""
        import cuzdan as _c
        self._sorgu_kur()
        self.app._ust_sekme_sec(self.app._tab_grafik)

        # Kip değişimi hatasız çizmeli
        self.app._grafik_kip_sec("gider")
        self.assertEqual(self.app.grafik_kip, "gider")
        self.assertEqual(
            self.app.grafik_kip_dugmeleri["gider"].cget("bg"), _c.BLUE)

        # Kategori sorgusunun doğruluğu: son 6 ay içinde Market 2500+3000=5500
        self.app._grafik_aralik_sec(6)
        aylar = self.app._grafik_ay_penceresi()
        isaretler = ",".join("?" * len(aylar))
        market = self.app.db.execute(
            f"SELECT SUM(tutar) FROM kayitlar WHERE tur='Gider' AND kategori='Market' "
            f"AND substr(tarih,1,7) IN ({isaretler})", aylar).fetchone()[0]
        self.assertEqual(market, 5500.0)

        # Gelir kipine geçiş de hatasız
        self.app._grafik_kip_sec("gelir")
        self.assertEqual(self.app.grafik_kip, "gelir")
        self.app._grafik_kip_sec("trend")   # başlangıç kipine dön


if __name__ == "__main__":
    unittest.main()
