# -*- coding: utf-8 -*-
"""Cüzdan'ın saf (arayüzsüz) işlevleri için birim testleri.

Çalıştırmak için:  python -m unittest -v

Tk penceresi açılmaz: yalnızca modül düzeyindeki yardımcı işlevler ve
Cuzdan sınıfının staticmethod'ları sınanır.
"""

import unittest
from datetime import date

from cuzdan import Cuzdan, like_kalip, para, tr_kucuk, tutar_coz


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


if __name__ == "__main__":
    unittest.main()
