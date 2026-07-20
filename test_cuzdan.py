# -*- coding: utf-8 -*-
"""Cüzdan'ın saf (arayüzsüz) işlevleri için birim testleri.

Çalıştırmak için:  python -m unittest -v

Tk penceresi açılmaz: yalnızca modül düzeyindeki yardımcı işlevler ve
Cuzdan sınıfının staticmethod'ları sınanır.
"""

import unittest

from cuzdan import Cuzdan, para, tr_kucuk, tutar_coz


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
