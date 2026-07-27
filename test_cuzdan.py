# -*- coding: utf-8 -*-
"""Cüzdan'ın saf (arayüzsüz) işlevleri için birim testleri.

Çalıştırmak için:  python -m unittest -v

Tk penceresi açılmaz: yalnızca modül düzeyindeki yardımcı işlevler ve
Cuzdan sınıfının staticmethod'ları sınanır.
"""

import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime

from cuzdan import (Cuzdan, like_kalip, para, tr_kucuk, tutar_coz,
                    kontrol_karakterlerini_temizle,
                    excel_enjeksiyonundan_temizle,
                    _db_saglik_kontrolu, _bozuk_dosyayi_karantinaya_al,
                    _yedekleri_listele, yedek_klasoru)


class TutarCozTest(unittest.TestCase):
    """En kritik davranış: nokta binlik, virgül kuruş ayırıcıdır.

    Bu testler 1.0.0'daki veri bozan hatayı kilitler — "1.500" o sürümde
    sessizce 1,50 ₺ olarak kaydediliyordu.
    """

    def test_binlik_ayirici_nokta(self):
        self.assertEqual(tutar_coz("1.500"), 1500.0)
        self.assertEqual(tutar_coz("12.000"), 12000.0)
        self.assertEqual(tutar_coz("1.234.567"), 1234567.0)

    def test_ondalik_ayirici_virgul(self):
        self.assertEqual(tutar_coz("1500,50"), 1500.5)
        self.assertEqual(tutar_coz("1,5"), 1.5)
        self.assertEqual(tutar_coz("0,05"), 0.05)

    def test_ikisi_birlikte(self):
        self.assertEqual(tutar_coz("1.500,50"), 1500.5)
        self.assertEqual(tutar_coz("1.234.567,89"), 1234567.89)

    def test_ayiricisiz(self):
        self.assertEqual(tutar_coz("1500"), 1500.0)
        self.assertEqual(tutar_coz("0"), 0.0)

    def test_susleri_temizler(self):
        # Hücrede gösterilen biçim ("−1.500,00 ₺") yeniden okunabilmeli
        self.assertEqual(tutar_coz("1.500,00 ₺"), 1500.0)
        self.assertEqual(tutar_coz("−1.500,00 ₺"), 1500.0)
        self.assertEqual(tutar_coz("+1.500,00 ₺"), 1500.0)
        self.assertEqual(tutar_coz("  1.500  "), 1500.0)
        self.assertEqual(tutar_coz("1 500,25"), 1500.25)  # bölünmez boşluk

    def test_gecersizler_none_doner(self):
        # Belirsiz gruplama sessizce yanlış yorumlanmaktansa reddedilir
        for kotu in ("1.5", "1.23", "1..5", "abc", "", "   ", "1,2,3",
                     "1,2a", "12.34.56", None):
            self.assertIsNone(tutar_coz(kotu), f"{kotu!r} kabul edilmemeliydi")

    def test_gidis_donus_kararli(self):
        """para() ile yazılan değer tutar_coz() ile aynen geri okunmalı —
        kullanıcı kaydettiği hücreyi tekrar açıp kapattığında tutar kaymamalı."""
        for deger in (0.05, 1.5, 1500.0, 1234567.89, 999999.99, 0.5):
            self.assertAlmostEqual(tutar_coz(para(deger)), deger, places=2)

    def test_isaret_yalnizca_basta(self):
        """İşaret sadece metnin başında geçerlidir — eskiden her yerden
        siliniyordu ve "1-5" sessizce 15 olarak çözülüyordu."""
        for kotu in ("1-5", "1.500-", "1+5", "15−0"):
            self.assertIsNone(tutar_coz(kotu), f"{kotu!r} kabul edilmemeliydi")

    def test_S09_yabanci_ondalik_bicimi_reddedilir(self):
        """S09: İngilizce ondalık biçimi (virgül binlik, nokta ondalık)
        yanlışlıkla yapıştırılırsa yanlış yorumlanmaktansa tamamen
        reddedilmeli. Bu zaten doğru davranıyordu — sözleşmeyi kilitler."""
        self.assertIsNone(tutar_coz("1,234.56"))

    def test_S16_hassasiyet_kaybeden_asiri_buyuk_tutar_reddedilir(self):
        """S16: Doğru gruplamalı ama 2**53'ü aşan bir tutar float
        hassasiyetini kaybeder — 9.007.199.254.740.993 sessizce
        9007199254740992.0'a (FARKLI bir tam sayıya) yuvarlanır. tutar_coz
        böyle değerleri artık reddetmeli; sınırın altındakiler etkilenmemeli."""
        self.assertIsNone(tutar_coz("9.007.199.254.740.993"))
        self.assertEqual(tutar_coz("9.007.199.254.740.992"), 9007199254740992.0)


class KontrolKarakterleriniTemizleTest(unittest.TestCase):
    """S23: NUL/kontrol karakterleri açıklama gibi serbest metin alanlarına
    sessizce karışmamalı."""

    def test_nul_ve_bel_silinir(self):
        self.assertEqual(kontrol_karakterlerini_temizle("aç\x00ıklama\x07"), "açıklama")

    def test_normal_metne_dokunmaz(self):
        self.assertEqual(kontrol_karakterlerini_temizle("Market alışverişi"),
                          "Market alışverişi")

    def test_bos_ve_none_guvenli(self):
        self.assertEqual(kontrol_karakterlerini_temizle(""), "")
        self.assertIsNone(kontrol_karakterlerini_temizle(None))


class ExcelEnjeksiyonTest(unittest.TestCase):
    """S49: OWASP CSV Injection — '=', '+', '-', '@' ile başlayan hücreler
    Excel'de formül olarak çalıştırılabilir."""

    def test_tetikleyici_karakterler_tirnaklanir(self):
        for tehlikeli in ("=1+1", "+1+1", "-1+1", "@SUM(A1)"):
            self.assertEqual(excel_enjeksiyonundan_temizle(tehlikeli), "'" + tehlikeli)

    def test_normal_metne_dokunmaz(self):
        self.assertEqual(excel_enjeksiyonundan_temizle("Market alışverişi"),
                          "Market alışverişi")

    def test_bos_ve_none_guvenli(self):
        self.assertEqual(excel_enjeksiyonundan_temizle(""), "")
        self.assertIsNone(excel_enjeksiyonundan_temizle(None))


class TekOrnekTest(unittest.TestCase):
    """Windows dışında (geliştirme/CI) tek-örnek denetimi atlanmalı: uygulama
    her zaman açılabilmeli."""

    def test_windows_disi_daima_true(self):
        import sys
        import cuzdan
        eski = sys.platform
        sys.platform = "linux"
        try:
            self.assertTrue(cuzdan._tek_ornek_denetle())
        finally:
            sys.platform = eski


class LikeKalipTest(unittest.TestCase):
    """Arama metnindeki % _ \\ karakterleri LIKE jokeri değil düz metindir;
    eskiden "%50" araması tüm kayıtları döndürüyordu."""

    def test_jokerler_kacislanir(self):
        self.assertEqual(like_kalip("%50"), "%\\%50%")
        self.assertEqual(like_kalip("a_b"), "%a\\_b%")
        self.assertEqual(like_kalip("t\\b"), "%t\\\\b%")

    def test_sqlite_ile_dogrulama(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE t (a TEXT)")
        db.executemany("INSERT INTO t VALUES (?)",
                       [("indirim %50",), ("normal kayıt",), ("alt_cizgi",)])

        def ara(metin):
            return [r[0] for r in db.execute(
                "SELECT a FROM t WHERE a LIKE ? ESCAPE '\\'",
                (like_kalip(metin),))]

        self.assertEqual(ara("%50"), ["indirim %50"])
        self.assertEqual(ara("_"), ["alt_cizgi"])
        self.assertEqual(ara("kayıt"), ["normal kayıt"])


class SorguAralikTest(unittest.TestCase):
    """Hazır tarih aralıkları: "Bu Ay"/"Bu Yıl" dönem filtresidir, "bugüne
    kadar" değil — ileri tarihli kayıtlar (örn. ay sonuna yazılmış kira)
    görünümden düşmemeli."""

    def test_bu_ay_ayin_sonuna_kadar(self):
        self.assertEqual(
            Cuzdan._sorgu_aralik_tarih("bu_ay", bugun=date(2026, 2, 14)),
            ("2026-02-01", "2026-02-28"))
        self.assertEqual(  # artık yıl
            Cuzdan._sorgu_aralik_tarih("bu_ay", bugun=date(2028, 2, 1)),
            ("2028-02-01", "2028-02-29"))

    def test_bu_yil_31_aralika_kadar(self):
        self.assertEqual(
            Cuzdan._sorgu_aralik_tarih("bu_yil", bugun=date(2026, 7, 22)),
            ("2026-01-01", "2026-12-31"))

    def test_ay_sayisi_gelecege_tasmaz(self):
        """"Bu Yıl" 31 Aralık'a kadar uzansa da aylık ortalama yalnızca
        YAŞANMIŞ aylara bölünmeli — 12'ye değil."""
        bugun = date.today()
        bas, bit = Cuzdan._sorgu_aralik_tarih("bu_yil", bugun=bugun)
        self.assertEqual(Cuzdan._sorgu_ay_sayisi(bas, bit, []), bugun.month)

    def test_ay_sayisi_gecmis_araliklar_degismez(self):
        self.assertEqual(
            Cuzdan._sorgu_ay_sayisi("2025-01-01", "2025-12-31", []), 12)
        self.assertEqual(
            Cuzdan._sorgu_ay_sayisi("2025-03-15", "2025-04-02", []), 2)


class ParaTest(unittest.TestCase):
    def test_turkce_bicim(self):
        self.assertEqual(para(1500), "1.500,00 ₺")
        self.assertEqual(para(1234567.891), "1.234.567,89 ₺")
        self.assertEqual(para(0), "0,00 ₺")

    def test_negatif(self):
        self.assertEqual(para(-1500.5), "-1.500,50 ₺")


class TurkceTest(unittest.TestCase):
    def test_tr_kucuk_noktali_i(self):
        # Python'un lower()'ı "I" -> "i" yapar; Türkçede "I" -> "ı" olmalı
        self.assertEqual(tr_kucuk("IŞIK"), "ışık")
        self.assertEqual(tr_kucuk("İSTANBUL"), "istanbul")
        self.assertIsNone(tr_kucuk(None))

    def test_bozuk_kod_sayfasi_onarimi(self):
        self.assertEqual(Cuzdan._turkce_duzelt("Ulaþým"), "Ulaşım")
        self.assertEqual(Cuzdan._turkce_duzelt("Saðlýk"), "Sağlık")
        # Zaten doğru olan metne dokunmaz
        self.assertEqual(Cuzdan._turkce_duzelt("Ulaşım"), "Ulaşım")


class TutarGecerliTest(unittest.TestCase):
    """Tuş doğrulaması: yazarken ARA değerlere izin vermeli (kaydetme anındaki
    katı denetim tutar_coz'un işidir)."""

    def test_yazim_sirasinda_izin(self):
        for ara_deger in ("", "1", "1.", "1.5", "1.500", "1.500,", "1.500,5"):
            self.assertTrue(Cuzdan._tutar_gecerli(ara_deger), ara_deger)

    def test_harf_ve_ikinci_virgul_reddedilir(self):
        for kotu in ("a", "1a", "1,2,3", "1 500"):
            self.assertFalse(Cuzdan._tutar_gecerli(kotu), kotu)


class OnekEsleTest(unittest.TestCase):
    DEGERLER = ["Gelir", "Gider", "Giyim"]

    def test_ilk_eslesme(self):
        self.assertEqual(Cuzdan._onek_esle(self.DEGERLER, "g", ""), "Gelir")

    def test_ayni_harfe_tekrar_basinca_doner(self):
        self.assertEqual(Cuzdan._onek_esle(self.DEGERLER, "g", "Gelir"), "Gider")
        self.assertEqual(Cuzdan._onek_esle(self.DEGERLER, "g", "Giyim"), "Gelir")

    def test_eslesme_yoksa_mevcut_kalir(self):
        self.assertEqual(Cuzdan._onek_esle(self.DEGERLER, "z", "Gelir"), "Gelir")


class AyAdiTest(unittest.TestCase):
    def test_kod_cozumu(self):
        self.assertEqual(Cuzdan._ay_adi("2026-07"), "Temmuz 2026")
        self.assertEqual(Cuzdan._ay_adi("2025-01"), "Ocak 2025")


class DbSaglikKontroluTest(unittest.TestCase):
    """Kurtarma Modu kabul testleri: cuzdan.db bozuk/erişilemez olsa bile
    açılış çökmemeli — sağlık kontrolü bunu güvenilir şekilde tespit etmeli."""

    def setUp(self):
        self.gecici = tempfile.mkdtemp(prefix="cuzdan_saglik_test_")
        self.yol = os.path.join(self.gecici, "cuzdan.db")

    def tearDown(self):
        shutil.rmtree(self.gecici, ignore_errors=True)

    def _gecerli_db_yaz(self):
        db = sqlite3.connect(self.yol)
        db.execute("CREATE TABLE kayitlar (id INTEGER PRIMARY KEY)")
        db.commit()
        db.close()

    def test_dosya_yoksa_ilk_kurulum_sayilir(self):
        """cuzdan.db hiç yok -> temiz kurulum akışı, kurtarma penceresi DEĞİL."""
        tamam, _ = _db_saglik_kontrolu(self.yol)
        self.assertTrue(tamam)

    def test_sifir_bayt_dosya_bozuk_sayilir(self):
        open(self.yol, "wb").close()
        tamam, gerekce = _db_saglik_kontrolu(self.yol)
        self.assertFalse(tamam)
        self.assertIn("0 bayt", gerekce)

    def test_ilk_4kb_sifirlanmis_kopya_bozuk_sayilir(self):
        self._gecerli_db_yaz()
        with open(self.yol, "r+b") as f:
            f.write(b"\x00" * 4096)
        tamam, _ = _db_saglik_kontrolu(self.yol)
        self.assertFalse(tamam)

    def test_gecerli_db_tamam_sayilir(self):
        self._gecerli_db_yaz()
        tamam, gerekce = _db_saglik_kontrolu(self.yol)
        self.assertTrue(tamam)
        self.assertEqual(gerekce, "tamam")


class KarantinaTest(unittest.TestCase):
    """Kabul testi: geri yükleme sonrası bozuk dosya karantinada duruyor,
    silinmemiş."""

    def setUp(self):
        self.gecici = tempfile.mkdtemp(prefix="cuzdan_karantina_test_")
        self.yol = os.path.join(self.gecici, "cuzdan.db")
        with open(self.yol, "wb") as f:
            f.write(b"bozuk icerik")

    def tearDown(self):
        shutil.rmtree(self.gecici, ignore_errors=True)

    def test_bozuk_dosya_silinmez_yeniden_adlandirilir(self):
        hedef = _bozuk_dosyayi_karantinaya_al(self.yol)
        self.assertFalse(os.path.exists(self.yol), "orijinal yol artık boş olmalı")
        self.assertTrue(os.path.exists(hedef), "karantina dosyası var olmalı")
        self.assertIn("cuzdan.bozuk.", os.path.basename(hedef))
        with open(hedef, "rb") as f:
            self.assertEqual(f.read(), b"bozuk icerik")

    def test_ust_uste_karantina_birbirinin_ustune_yazmaz(self):
        hedef1 = _bozuk_dosyayi_karantinaya_al(self.yol)
        with open(self.yol, "wb") as f:
            f.write(b"ikinci bozuk dosya")
        hedef2 = _bozuk_dosyayi_karantinaya_al(self.yol)
        self.assertNotEqual(hedef1, hedef2)
        self.assertTrue(os.path.exists(hedef1))
        self.assertTrue(os.path.exists(hedef2))


class YedekleriListeleTest(unittest.TestCase):
    def setUp(self):
        self.gecici = tempfile.mkdtemp(prefix="cuzdan_yedekler_test_")
        self.eski_appdata = os.environ.get("APPDATA")
        os.environ["APPDATA"] = self.gecici

    def tearDown(self):
        if self.eski_appdata is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = self.eski_appdata
        shutil.rmtree(self.gecici, ignore_errors=True)

    def test_bos_klasor_bos_liste_doner(self):
        self.assertEqual(_yedekleri_listele(), [])

    def test_dosya_adindan_zaman_cozulup_en_yeni_once_gelir(self):
        klasor = yedek_klasoru()
        for damga in ("20260101_090000", "20260315_120000"):
            with open(os.path.join(klasor, f"cuzdan_{damga}.db"), "wb") as f:
                f.write(b"x" * 100)
        sonuc = _yedekleri_listele()
        self.assertEqual(len(sonuc), 2)
        # en yeni (Mart) önce gelmeli
        self.assertEqual(sonuc[0][1], datetime(2026, 3, 15, 12, 0, 0))
        self.assertEqual(sonuc[1][1], datetime(2026, 1, 1, 9, 0, 0))
        self.assertEqual(sonuc[0][2], 100)


if __name__ == "__main__":
    unittest.main()
