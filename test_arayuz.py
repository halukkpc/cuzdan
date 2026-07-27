# -*- coding: utf-8 -*-
"""Arayüz + veritabanı tümleşik testleri.

Gerçek bir Tk penceresi (gizli) ve geçici bir veritabanı ile çalışır; her test
kendi temiz %APPDATA%\\Cuzdan klasörünü alır. Ekranı olmayan bir ortamda
(başsız sunucu) testler atlanır.

Çalıştırmak için:  python -m unittest -v
"""

import os
import time
import shutil
import tempfile
import unittest
from datetime import date, timedelta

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
            def showwarning(baslik, mesaj, **kw):
                test.diyaloglar.append(("warning", baslik, mesaj))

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

    def _excel_disa_aktar_bekle(self, fonksiyon, hedef, sinir_sn=10):
        """excel_aktar/_sorgu_excel_aktar arka planda bir thread + after()
        yoklamasıyla çalışır (bkz. _excel_yaz); test, dosya diyaloğunu sahte
        hedefe yönlendirip iş bitene kadar Tk döngüsünü elle pompalar."""
        import cuzdan as _c

        class SahteDosyaDiyalogu:
            @staticmethod
            def asksaveasfilename(**kw):
                return hedef

        eski_fd = _c.filedialog
        _c.filedialog = SahteDosyaDiyalogu
        try:
            fonksiyon()
            baslangic = time.time()
            while getattr(self.app, "_excel_isliyor", False) and time.time() - baslangic < sinir_sn:
                self.app.update()
                time.sleep(0.02)
        finally:
            _c.filedialog = eski_fd

    # -------------------------------------------------------------- testler
    def _commiti_patlat(self):
        """sqlite3.Connection C tipinde olduğundan .commit'i doğrudan
        monkeypatch edilemiyor (read-only attribute); commit() dışında her
        şeyi gerçek bağlantıya yönlendiren şeffaf bir vekil ile sarar."""
        class _PatlayanCommit:
            def __init__(self, gercek):
                self._gercek = gercek

            def commit(self):
                raise RuntimeError("simüle edilmiş disk hatası")

            def __getattr__(self, ad):
                return getattr(self._gercek, ad)

        gercek = self.app.db
        self.app.db = _PatlayanCommit(gercek)
        return gercek

    def test_S53_tekil_kayitta_commit_hatasi_hayalet_giris_birakmaz(self):
        """S53: Tekil hücre kaydında (batch değil) commit başarısız olursa
        satir_dbid ve geri-al yığını DB ile tutarsız kalmamalı — DB'de
        olmayan bir kayda işaret eden "hayalet" bir undo girişi kalmamalı.
        Önceki davranışta _geri_al_kaydet, commit'ten ÖNCE çağrılıyordu;
        commit patlarsa bookkeeping geri alınmıyordu."""
        r = self.bos_satir()
        self.yaz(r, 1, self.tarih)
        self.yaz(r, 2, "Gelir")
        self.yaz(r, 3, "Maaş")
        self.yaz(r, 4, "")
        self.yaz(r, 5, "500")

        yigin_uzunlugu_once = len(self.app._geri_al_yigini)
        gercek_db = self._commiti_patlat()
        try:
            self.app._satiri_kaydet(r)
        finally:
            self.app.db = gercek_db

        self.assertEqual(len(self.kayitlar()), 0, "commit başarısız oldu, kayıt DB'de olmamalı")
        self.assertIsNone(self.app.satir_dbid.get(r),
                          "satir_dbid, DB'de olmayan bir kayda işaret etmemeli")
        self.assertEqual(len(self.app._geri_al_yigini), yigin_uzunlugu_once,
                         "başarısız yazma geri-al yığınına hayalet giriş eklememeli")
        self.assertFalse(self.app.db.in_transaction, "rollback sonrası açık işlem kalmamalı")
        self.assertTrue(any(d[0] == "error" for d in self.diyaloglar),
                        "kullanıcıya hata bildirilmeli")

    def test_S53_var_olan_kayitta_commit_hatasi_eski_hali_korur(self):
        """S53: Var olan bir kaydı güncellerken commit başarısız olursa
        DB'deki eski değer korunmalı, satir_dbid eski dbid'yi göstermeli."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gelir", "Maaş", "", "500")
        eski_dbid = self.app.satir_dbid[r]

        self.yaz(r, 5, "999")
        gercek_db = self._commiti_patlat()
        try:
            self.app._satiri_kaydet(r)
        finally:
            self.app.db = gercek_db

        self.assertEqual(self.kayitlar()[0][4], 500.0, "eski tutar korunmalı")
        self.assertEqual(self.app.satir_dbid[r], eski_dbid)
        self.assertFalse(self.app.db.in_transaction)

    def test_GS09_kilitli_veritabaninda_yazma_zarifce_basarisiz_olur(self):
        """GS-09: Tekil-örnek kilidi bir şekilde aşılıp aynı db dosyasını
        başka bir bağlantı/process kilitli tutarsa, gerçek bir
        sqlite3.OperationalError ('database is locked') fırlar. S53'te
        RuntimeError SİMÜLE edilmişti — burada GERÇEK bir ikinci sqlite3
        bağlantısıyla BEGIN EXCLUSIVE kilidi kurup Küme B'nin genel
        write-failure korumasının bu gerçek istisna türünü de kapsadığını
        kanıtlıyoruz (uygulama çökmemeli, veri tutarsız kalmamalı)."""
        import sqlite3
        import cuzdan as _c
        r = self.bos_satir()
        self.yaz(r, 1, self.tarih)
        self.yaz(r, 2, "Gelir")
        self.yaz(r, 3, "Maaş")
        self.yaz(r, 4, "")
        self.yaz(r, 5, "500")

        yigin_uzunlugu_once = len(self.app._geri_al_yigini)
        veri_yol = _c.veri_yolu()

        # Varsayılan 5s timeout testi yavaşlatmasın diye kısa timeout'lu taze
        # bir bağlantıyla app.db'yi geçici değiştiriyoruz.
        eski_db = self.app.db
        self.app.db = sqlite3.connect(veri_yol, timeout=0.3)
        kilitleyici = sqlite3.connect(veri_yol, timeout=0.3)
        kilitleyici.execute("BEGIN EXCLUSIVE")
        try:
            self.app._satiri_kaydet(r)
        finally:
            kilitleyici.rollback()
            kilitleyici.close()
            self.app.db.close()
            self.app.db = eski_db

        self.assertEqual(len(self.kayitlar()), 0,
                         "kilitliyken yazma başarısız olmalı, kayıt oluşmamalı")
        self.assertIsNone(self.app.satir_dbid.get(r))
        self.assertEqual(len(self.app._geri_al_yigini), yigin_uzunlugu_once,
                         "başarısız yazma geri-al yığınına hayalet giriş eklememeli")
        self.assertTrue(any(d[0] == "error" for d in self.diyaloglar),
                        "kullanıcıya hata bildirilmeli")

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

    def test_VG19_duzenlenen_satir_silinince_editor_orphan_kalmaz(self):
        """VG-19: Bir satırın hücresi (örn. Kategori combobox'ı) açık
        düzenlemedeyken AYNI satır sağ tık → Sil ile silinirse editör
        widget'ı artık var olmayan bir satıra bağlı 'orphan' kalıp TclError
        fırlatabilir mi? _kaydi_sil -> yenile() -> listele()'nin İLK satırı
        _editoru_iptal() olduğundan güvenli olması bekleniyor — bunu
        varsaymak yerine kanıtlıyoruz."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gelir", "Maaş", "", "85.000")

        self.app._hucre_ac(r, 3)  # Kategori combobox'ını aç, kapatma
        self.assertIsNotNone(self.app._aktif_ed, "editör açık olmalı")
        acik_widget = self.app._aktif_ed["widget"]

        self.app._kaydi_sil(r, sor=False)  # aynı satırı, editör açıkken sil

        self.assertIsNone(self.app._aktif_ed, "silme sonrası editör referansı temiz kalmalı")
        self.assertFalse(acik_widget.winfo_exists(),
                         "eski editör widget'ı yok edilmiş olmalı, ekranda asılı kalmamalı")
        self.assertEqual(len(self.kayitlar()), 0)

        # Grid hâlâ tepki veriyor mu (orphan referans yüzünden kilitlenmedi mi)?
        self.app._geri_al()
        self.assertEqual(len(self.kayitlar()), 1, "silme sonrası Ctrl+Z hâlâ çalışmalı")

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

    def test_yil_degistirip_geri_donunce_secili_ay_hatirlanir(self):
        """Kullanıcı bir yılda belirli bir ay sekmesindeyken başka bir yıla
        (özellikle görünür ayı olmayan boş bir gelecek yıla) geçip geri
        dönerse, o yıldaki EN SON seçili ay geri gelmeli — 'Tüm Yıl'a
        sıfırlanmamalı. Eskiden secili_ay tek bir global değişkendi; boş bir
        yıla uğramak onu 0'a düşürüyor ve bu sıfırlanma geri dönüşte de
        kalıcı oluyordu (hiçbir kural onu geri getirmiyordu)."""
        temmuz = 7
        self.app._ay_sec(temmuz)
        self.assertEqual(self.app.secili_ay, temmuz)

        # '+' ile boş bir gelecek yıl ekle (görünür ayı yok varsayılan olarak)
        self.app._arti_tiklandi()
        yeni_yil = self.app.secili_yil
        self.assertEqual(self.app.ay_gorunur, [], "yeni boş yılda hiç ay görünür olmamalı")
        self.assertEqual(self.app.secili_ay, 0, "boş yılda ay seçimi 'Tüm Yıl'a düşer (beklenen)")

        # Eski yıla geri dön: Temmuz hatırlanmalı
        self.app._yil_sec(self.bugun.year)
        self.assertEqual(self.app.secili_ay, temmuz,
                         "eski yıla dönünce en son seçili ay geri gelmeli")

        # Yeni (boş) yıla tekrar gidince o yılın kendi durumu (Tüm Yıl) korunmalı
        self.app._yil_sec(yeni_yil)
        self.assertEqual(self.app.secili_ay, 0)

    def test_veri_kalmayan_yil_sekmesi_kaldirilir(self):
        """_yil_dugmesi_ekle salt-ekler, hiç silmez — bir yılın SON kaydı
        silindiğinde (ör. yanlışlıkla girilip düzeltilen bir tarih) o yılın
        sekmesi süresiz ekranda asılı kalıyordu. Veri kalmayan, '+' ile de
        eklenmemiş bir yıl sekmesi bir sonraki yenile()'de kaldırılmalı."""
        gecmis_yil = self.bugun.year - 1
        r = self.bos_satir()
        self.satir_gir(r, f"05.06.{gecmis_yil}", "Gider", "Market", "", "100")
        self.assertIn(gecmis_yil, self.app.yil_sirasi, "yeni yılın sekmesi eklenmeli")

        # Kayıt geçerli ay/yıl filtresinin dışına düştüğünden ızgaradan kalktı
        # (bkz. _satiri_kaydet "gorunur" kontrolü) — eski "r" artık geçersiz.
        # O yıla/aya geçip gerçek satır referansını yeniden alıyoruz.
        self.app._yil_sec(gecmis_yil)
        self.app._ay_sec(6)
        hedef_r = next(rr for rr in self.app._veri_satir_sirasi
                      if self.app.satir_dbid.get(rr) is not None)
        self.app._kaydi_sil(hedef_r, sor=False)

        self.assertNotIn(gecmis_yil, self.app.yil_sirasi,
                         "veri kalmayan, '+' ile eklenmemiş yıl sekmesi kaldırılmalı")
        # Bugünün yılı her zaman kalmalı
        self.assertIn(self.bugun.year, self.app.yil_sirasi)

    def test_arti_ile_eklenen_bos_yil_yenile_sonrasi_kalir(self):
        """'+' ile bilerek eklenmiş boş bir yıl, veri olmasa bile yenile()
        sonrasında KALDIRILMAMALI — yalnızca kullanıcının kendi sağ tık
        onayıyla silinebilir (mevcut _yil_sag_tik davranışı korunmalı)."""
        yeni_yil = self.app.yil_sirasi[-1] + 1
        self.app._arti_tiklandi()
        self.assertIn(yeni_yil, self.app.yil_sirasi)

        self.app.yenile()
        self.assertIn(yeni_yil, self.app.yil_sirasi,
                      "'+' ile eklenen boş yıl otomatik kaldırılmamalı")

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

    def test_ozet_kartlari_pencere_daralinca_esit_kalir(self):
        """Toplam Gelir/Gider/Bakiye kartları pencere daralıp genişleyince
        HER ZAMAN eşit genişlikte kalmalı (uniform grid grubu). Önceden
        pack(side='left', expand=True) kullanılıyordu — alan yetmeyince
        SON paketlenen (Bakiye) diğerleri doğal genişliğini koruyana kadar
        orantısız küçülüyordu (ölçülerek doğrulandı: 169/169/32 gibi)."""
        for genislik in (1400, 1000, 800, 650):
            self.app.geometry(f"{genislik}x800")
            self.app.update()
            g = self.app.l_gelir.master.master.winfo_width()
            d = self.app.l_gider.master.master.winfo_width()
            b = self.app.l_bakiye.master.master.winfo_width()
            self.assertEqual(g, d, f"{genislik}px'te Gelir/Gider eşit olmalı")
            self.assertEqual(d, b, f"{genislik}px'te Gider/Bakiye eşit olmalı")

    def test_izgara_sutunlari_hepsi_ayni_yonde_tepki_verir(self):
        """Pencere daralıp genişleyince yalnızca Açıklama DEĞİL, tüm veri
        sütunları (Tarih/Tür/Kategori/Açıklama/Tutar) birlikte
        büyüyüp/küçülmeli — IZGARA_KOLONLAR'daki weight artık hepsinde 1."""
        # izg_canvas'ın <Configure> tabanlı genişlik aktarımı (bkz. __init__)
        # pencere haritalanmadan (withdraw sonrası) doğru tetiklenmiyor —
        # deiconify ile ölçüm için geçici olarak görünür yapıyoruz.
        self.app.deiconify()
        self.app.geometry("1500x800")
        self.app.update()
        genis = [self.app.izgara.grid_bbox(c, 1)[2] for c in range(1, 6)]

        self.app.geometry("950x800")
        self.app.update()
        dar = [self.app.izgara.grid_bbox(c, 1)[2] for c in range(1, 6)]

        # Yalnızca Açıklama (indeks 3) değişmiş olması eski (bozuk) davranıştı;
        # artık en az iki sütun DAHA değişmeli.
        degisen = sum(1 for g, d in zip(genis, dar) if g != d)
        self.assertGreater(degisen, 1,
                           "yalnızca tek bir sütun değil, birden çok sütun tepki vermeli")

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

    def test_shift_tikla_satir_araligi_secer(self):
        """Bir satır numarasına düz tıklayıp başka birine Shift+tıklamak,
        ikisi arasındaki TÜM satırları 'satir_araligi' kipinde seçmeli —
        Excel'deki Shift+Click davranışı."""
        for i in range(5):
            self.satir_gir(self.bos_satir(i), self.tarih, "Gider", "Market",
                           f"kayit {i}", "10")

        satirlar = list(self.app._veri_satir_sirasi[:5])
        self.app._aktif_hucre_ayarla(satirlar[1], 1, kip="satir")  # çapa: 2. satır
        self.app._satir_araligi_tikla(satirlar[3])                # 4. satıra shift+click

        self.assertEqual(self.app._secim_kipi, "satir_araligi")
        self.assertEqual(self.app._secili_araligi_satirlari, satirlar[1:4],
                         "2., 3. ve 4. satırlar (ikisi dahil) seçili olmalı")

    def test_shift_tikla_ters_yonde_de_calisir(self):
        """Çapadan GERİYE doğru Shift+tıklamak da (son satırdan ilk satıra)
        aynı aralığı seçmeli — yön önemli olmamalı."""
        for i in range(4):
            self.satir_gir(self.bos_satir(i), self.tarih, "Gider", "Market",
                           f"kayit {i}", "10")
        satirlar = list(self.app._veri_satir_sirasi[:4])

        self.app._aktif_hucre_ayarla(satirlar[3], 1, kip="satir")  # çapa: son satır
        self.app._satir_araligi_tikla(satirlar[0])                 # ilk satıra shift+click

        self.assertEqual(self.app._secili_araligi_satirlari, satirlar[0:4])

    def test_satir_araligi_toplu_silinir_ve_geri_alinir(self):
        """Shift+Click ile seçilen aralıkta Delete: onaydan sonra SADECE
        seçili aralıktaki kayıtlar silinmeli, dışındakiler korunmalı; tek
        Ctrl+Z hepsini tek adımda geri getirmeli."""
        for i in range(5):
            self.satir_gir(self.bos_satir(i), self.tarih, "Gider", "Market",
                           f"kayit {i}", "10")
        satirlar = list(self.app._veri_satir_sirasi[:5])
        self.assertEqual(len(self.kayitlar()), 5)

        self.app._aktif_hucre_ayarla(satirlar[1], 1, kip="satir")
        self.app._satir_araligi_tikla(satirlar[3])  # 2.,3.,4. satırlar seçili

        self.diyaloglar.clear()
        self.app._secimi_temizle()

        self.assertEqual(len(self.kayitlar()), 2, "yalnızca seçili 3 kayıt silinmeli")
        kalan_aciklamalar = {k[3] for k in self.kayitlar()}
        self.assertEqual(kalan_aciklamalar, {"kayit 0", "kayit 4"})
        self.assertTrue(any(t == "askyesno" for t, _, _ in self.diyaloglar),
                        "toplu silme onay istemeli")

        self.app._geri_al()
        self.assertEqual(len(self.kayitlar()), 5, "tek Ctrl+Z aralığın tamamını geri getirmeli")

    def test_satir_araligi_kopyalanir(self):
        """Shift+Click ile seçilen aralıkta Ctrl+C, aralıktaki TÜM satırları
        (sekme/satır-sonu ayraçlı) panoya kopyalamalı."""
        for i in range(3):
            self.satir_gir(self.bos_satir(i), self.tarih, "Gider", "Market",
                           f"kayit {i}", "10")
        satirlar = list(self.app._veri_satir_sirasi[:3])

        self.app._aktif_hucre_ayarla(satirlar[0], 1, kip="satir")
        self.app._satir_araligi_tikla(satirlar[2])
        self.app._hucre_kopyala()

        pano = self.app.clipboard_get().splitlines()
        self.assertEqual(len(pano), 3)
        for satir in pano:
            self.assertEqual(len(satir.split("\t")), 5)

    def test_toplu_silme_commit_hatasinda_hicbir_kayit_silinmez(self):
        """Toplu silme (Shift+Click aralığı ya da Ctrl+A) sırasında commit
        başarısız olursa (_toplu_islem koruması) HİÇBİR kayıt silinmemeli —
        ya hepsi ya hiçbiri. _hepsini_sil eskiden bu korumaya sahip
        değildi; artık paylaşılan _secili_satirlari_sil üzerinden geçiyor."""
        for i in range(3):
            self.satir_gir(self.bos_satir(i), self.tarih, "Gider", "Market",
                           f"kayit {i}", "10")
        self.assertEqual(len(self.kayitlar()), 3)

        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hepsini_sec()

        gercek_db = self._commiti_patlat()
        try:
            self.app._secimi_temizle()
        finally:
            self.app.db = gercek_db

        self.assertEqual(len(self.kayitlar()), 3, "commit başarısız oldu, hiçbir kayıt silinmemeli")
        self.assertFalse(self.app.db.in_transaction)
        self.assertTrue(any(d[0] == "error" for d in self.diyaloglar))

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

    def test_S49_disa_aktarimda_formul_enjeksiyonu_zararsizlastirilir(self):
        """S49: Açıklaması "=" ile başlayan bir kayıt Excel'e aktarılırsa,
        openpyxl bir string "=" ile başladığında hücreyi otomatik FORMÜL
        tipine (data_type='f') çeviriyor — dosya kullanıcı tarafından
        Excel'de açıldığında bu içerik ÇALIŞTIRILABİLİR (klasik CSV/XLSX
        injection). Kanıtladım: openpyxl'e "'=1+1" (önünde tek tırnak)
        yazılırsa data_type='s' (düz metin) olarak kalıyor — OWASP CSV
        Injection önerisiyle aynı zararsızlaştırma."""
        self.satir_gir(self.bos_satir(), self.tarih, "Gider", "Market",
                       "=1+1", "50")
        hedef = os.path.join(self.gecici, "disa.xlsx")
        self._excel_disa_aktar_bekle(self.app.excel_aktar, hedef)

        from openpyxl import load_workbook
        wb = load_workbook(hedef)
        ws = wb.active
        hucre = ws.cell(row=2, column=4)  # 1. satır başlık, 2. satır ilk kayıt
        self.assertNotEqual(hucre.data_type, "f",
                            "açıklama Excel'de formül olarak yorumlanabilir bir tipte yazılmamalı")
        self.assertTrue(str(hucre.value).startswith("'"),
                        "tehlikeli önek tek tırnakla zararsızlaştırılmalı")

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

    def test_gunde_bir_kez_yedek_alinir(self):
        """Kabul ölçütü: aynı gün içinde _yedek_al() birden çok kez
        çağrılması (aç/kapa döngüleri) ikinci bir dosya ÜRETMEMELİ."""
        import glob
        import cuzdan as _c
        bugun = date.today().strftime("%Y%m%d")
        kalip = os.path.join(_c.yedek_klasoru(), f"cuzdan_{bugun}_*.db")
        # setUp sırasında Cuzdan() kurulurken zaten bir yedek alınmış olmalı
        self.assertEqual(len(glob.glob(kalip)), 1)
        self.app._yedek_al()
        self.app._yedek_al()
        self.assertEqual(len(glob.glob(kalip)), 1,
                         "aynı gün ikinci/üçüncü çağrı yeni dosya üretmemeli")

    def test_son_7_yedek_tutulur(self):
        """Kabul ölçütü: rotasyon sonrası en fazla 7 yedek dosyası kalmalı."""
        import glob
        import cuzdan as _c
        klasor = _c.yedek_klasoru()
        # setUp sırasında bugüne ait 1 yedek zaten var; 8 tane daha ESKİ
        # tarihli sahte yedek ekleyip toplam 9 dosya oluşturalım
        for i in range(8):
            gun = date.today() - timedelta(days=i + 1)
            damga = gun.strftime("%Y%m%d") + f"_{i:02d}0000"
            with open(os.path.join(klasor, f"cuzdan_{damga}.db"), "wb") as f:
                f.write(b"x")
        self.assertEqual(len(glob.glob(os.path.join(klasor, "cuzdan_*.db"))), 9)
        self.app._yedek_al()
        kalan = glob.glob(os.path.join(klasor, "cuzdan_*.db"))
        self.assertEqual(len(kalan), 7, "yalnızca son 7 yedek kalmalı")

    def test_pragma_degerleri_loglaniyor(self):
        """Kabul ölçütü: açılışta GERÇEK pragma değerleri (varsayım değil)
        sorgulanıp hata.log'a yazılmalı."""
        import cuzdan as _c
        log_yolu = os.path.join(_c.veri_klasoru(), "hata.log")
        onceki_boy = os.path.getsize(log_yolu) if os.path.exists(log_yolu) else 0
        self.app._pragma_denetle_logla()
        with open(log_yolu, encoding="utf-8") as f:
            f.seek(onceki_boy)
            yeni_icerik = f.read()
        self.assertIn("pragma:", yeni_icerik)
        self.assertIn("journal_mode=", yeni_icerik)
        self.assertIn("synchronous=", yeni_icerik)
        self.assertIn("foreign_keys=", yeni_icerik)

    def test_esizamanli_yazma_sirasinda_yedek_tutarli_kaliyor(self):
        """Kabul testi: kaynak bağlantıda commit edilmemiş bir işlem AÇIKKEN
        _db_yedekle_dosyaya çağrılırsa KİLİTLENMEMELİ (canlı doğrulandı:
        self.db.backup(), açık işlem varken çağrılırsa SQLite içeride
        SQLITE_BUSY'yi süresiz yeniden deneyip uygulamayı tamamen
        kilitleyebiliyordu — _db_yedekle_dosyaya artık önce commit ederek
        bunu engelliyor). Üretilen yedek quick_check'ten geçmeli ve normal
        commit akışına uygun olarak İKİ kaydı da içermeli."""
        import sqlite3
        self.app.db.execute(
            "INSERT INTO kayitlar (tarih,tur,kategori,aciklama,tutar) "
            "VALUES ('2026-01-01','Gelir','Maaş','',1000)")
        self.app.db.commit()
        # commit EDİLMEMİŞ ikinci bir yazma açık kalsın
        self.app.db.execute(
            "INSERT INTO kayitlar (tarih,tur,kategori,aciklama,tutar) "
            "VALUES ('2026-01-02','Gider','Market','',50)")
        self.assertTrue(self.app.db.in_transaction)

        hedef = os.path.join(self.gecici, "esizamanli_yedek.db")
        self.app._db_yedekle_dosyaya(hedef)  # kilitlenmemeli

        self.assertFalse(self.app.db.in_transaction,
                         "yedek almadan önce açık işlem otomatik commit edilmeli")
        kopya = sqlite3.connect(hedef)
        try:
            sonuc = kopya.execute("PRAGMA quick_check").fetchone()
            sayi = kopya.execute("SELECT COUNT(*) FROM kayitlar").fetchone()[0]
        finally:
            kopya.close()
        self.assertEqual(sonuc[0], "ok", "yedek bozuk olmamalı")
        self.assertEqual(sayi, 2, "önce commit edildiği için iki kayıt da yedekte olmalı")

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

    def test_oturum_kapanisinda_wm_save_yourself_kapatir(self):
        """Kabul testi: Windows oturum kapatma/yeniden başlatma penceremize
        WM_DELETE_WINDOW DEĞİL WM_QUERYENDSESSION gönderir; Tk bunu (bkz.
        win/tkWinWm.c) ayrı bir "WM_SAVE_YOURSELF" protokolüne çevirir. Bu
        protokole _kapat bağlı olmazsa oturum kapanışında açık düzenleme
        commit edilmez, kapanış yedeği alınmaz, DB düzgün kapanmaz."""
        komut = self.app.protocol("WM_SAVE_YOURSELF")
        self.assertTrue(komut, "WM_SAVE_YOURSELF için bir işleyici kayıtlı olmalı")

        self.app.tk.call(komut)  # gerçek işleyiciyi (_kapat) tetikler

        with self.assertRaises(Exception):
            self.app.db.execute("SELECT 1")  # _kapat db.close() çağırmış olmalı

    def test_S30_coklu_satir_iceren_tirnakli_hucre_tek_kayit_olarak_yapistirilir(self):
        """S30: Excel, Alt+Enter ile çok satırlı yazılmış bir hücreyi panoya
        ÇİFT TIRNAK içinde koyar (embedded \\r\\n tırnağın İÇİNDE kalır).
        Elle splitlines() bunu farkında olmadan 3 ayrı ızgara satırına
        bölüyordu — csv.reader (tab ayraçlı, tırnak duyarlı) tek hücrenin
        tek kayıt olarak kalmasını sağlamalı."""
        blok = f'{self.tarih}\tGider\tMarket\t"satır1\r\nsatır2\r\nsatır3"\t50\r\n'
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        self.assertEqual(len(self.kayitlar()), 1,
                         "tek hücredeki çok satırlı içerik TEK kayıt olarak kalmalı")
        self.assertEqual(self.kayitlar()[0][3], "satır1\nsatır2\nsatır3")
        self.assertEqual(self.kayitlar()[0][4], 50.0)

    def test_S50_tirnak_ve_virgul_iceren_aciklama_dogru_ayristirilir(self):
        """S50: Açıklamada hem virgül hem çift tırnak varsa Excel alanı
        tırnak içine alıp içerideki tırnakları ikileştirir (RFC4180 usulü).
        Elle split('\\t') bunu çözemiyor, tırnakları olduğu gibi (kaçırılmamış)
        bırakıyordu."""
        blok = f'{self.tarih}\tGider\tMarket\t"İstanbul, ""kira"" ödemesi"\t50'
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        self.assertEqual(len(self.kayitlar()), 1)
        self.assertEqual(self.kayitlar()[0][3], 'İstanbul, "kira" ödemesi')

    def test_S48_disa_aktarilan_gider_tam_satir_geri_yapistirilinca_gider_kalir(self):
        """S48: excel_aktar Gider'i xlsx'e NEGATİF sayı yazar (bkz. _excel_yaz:
        `tutar if tur=="Gelir" else -tutar`). Kullanıcı bu satırı Excel'de
        kopyalayıp TAM SATIR olarak (Tür sütunu DAHİL, S15'ten farklı olarak)
        geri yapıştırırsa: Tür aynı pasteteki "Gider" değeriyle birlikte
        geldiğinden işaret-tür TUTARLI'dır ve satır Gider/500 olarak
        kaydedilmeli — S15'teki gibi tümden reddedilmemeli."""
        blok = f"{self.tarih}\tGider\tMarket\t\t-500"
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        self.assertEqual(len(self.kayitlar()), 1,
                         "işaret Tür'le tutarlı: satır kaydedilmeli")
        self.assertEqual(self.kayitlar()[0][1], "Gider")
        self.assertEqual(self.kayitlar()[0][4], 500.0)

    def test_S15_hala_gecerli_tur_dokunulmadan_isaretli_tutar_reddedilir(self):
        """S15 regresyon kontrolü: Cluster C, tutar_coz'un işaret davranışını
        DEĞİŞTİRDİ (artık ASCII "-" de tekrar kabul ediliyor, ama anlam
        kontrolü satır seviyesine taşındı). Yalnızca Tutar hücresine
        (Tür'e dokunmadan) işaretli bir değer yapıştırmak hâlâ reddedilmeli."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gelir", "Maaş", "", "500")

        self.app.clipboard_clear()
        self.app.clipboard_append("-999")
        self.app.update()
        self.app._aktif_hucre_ayarla(r, 5)
        self.app._hucre_yapistir()

        self.assertEqual(self.kayitlar()[0][4], 500.0,
                         "Tür'le tutarsız işaret reddedilip eski değer korunmalı")

    def test_DIAG2_mevcut_kayitlar_varken_arada_ay_disi_veri_bozulmuyor(self):
        """TEŞHİS 2: Önceden GERÇEK kayıtlar varken (blank olmayan satırlar),
        yapıştırma bloğunun ORTASINDA ay-dışı bir satır olursa ve bu satır
        yenile()'yi tetiklerse, döngünün SONRAKİ satırları (baslangic+dr ile
        hesaplanan, artık YENİDEN KURULMUŞ _veri_satir_sirasi üzerinde stale
        bir indeks) var olan bir kaydın üzerine mi yazıyor, yoksa doğru boş
        satıra mı gidiyor? Veri bütünlüğünü (kayıp/üzerine yazma/kopya var
        mı) doğrudan kontrol ediyoruz."""
        # Önce 2 gerçek kayıt (mevcut ay içinde) oluştur
        self.satir_gir(self.bos_satir(0), self.tarih, "Gider", "Market", "ONCEDEN_1", "11")
        self.satir_gir(self.bos_satir(1), self.tarih, "Gider", "Market", "ONCEDEN_2", "22")
        self.assertEqual(len(self.kayitlar()), 2)

        farkli_ay = f"05.01.{self.bugun.year}" if self.bugun.month != 1 else f"05.02.{self.bugun.year}"
        # Aktif hücreyi ilk BOŞ satıra taşı (2 gerçek kayıttan sonrası)
        bos_r = self.app._veri_satir_sirasi[2]
        self.app._aktif_hucre_ayarla(bos_r, 1)

        blok = "\r\n".join([
            f"{self.tarih}\tGider\tMarket\tYENI_1\t100",
            f"{self.tarih}\tGider\tMarket\tYENI_2\t200",
            f"{farkli_ay}\tGider\tMarket\tYENI_3_AYDISI\t300",  # ortada, rebuild tetikler
            f"{self.tarih}\tGider\tMarket\tYENI_4\t400",
            f"{self.tarih}\tGider\tMarket\tYENI_5\t500",
        ])
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._hucre_yapistir()

        # Ay-dışı kayıt DB'de var ama görünmüyor; tüm DB'yi sorgula
        tum = self.app.db.execute(
            "SELECT aciklama, tutar FROM kayitlar ORDER BY id").fetchall()
        with open("_diag2_sonuc.txt", "w", encoding="utf-8") as f:
            f.write(f"toplam_kayit={len(tum)}\n")
            for row in tum:
                f.write(repr(row) + "\n")

        beklenen = {"ONCEDEN_1": 11.0, "ONCEDEN_2": 22.0, "YENI_1": 100.0,
                   "YENI_2": 200.0, "YENI_3_AYDISI": 300.0, "YENI_4": 400.0,
                   "YENI_5": 500.0}
        gercek = {ac: tt for ac, tt in tum}
        self.assertEqual(len(tum), 7, f"7 kayıt olmalı, {len(tum)} var — veri kaybı/kopya riski")
        self.assertEqual(gercek, beklenen,
                         "hiçbir kayıt kaybolmamalı/üzerine yazılmamalı/karışmamalı")

    def test_DIAG3_var_olan_satirlarin_ustune_yapistirmada_arada_ay_disi(self):
        """TEŞHİS 3: Yapıştırma VAR OLAN (blank olmayan) satırların üzerine
        başlarsa (baslangic < mevcut eşleşen kayıt sayısı) ve blokta ortada
        ay-dışı bir satır varsa — DIAG2'deki 'baslangic >= eşleşen sayısı'
        güvenlik koşulu artık sağlanmıyor. Bu durumda gerçek bir üzerine
        yazma/kayıp riski var mı, doğrudan kontrol ediyoruz."""
        for i in range(4):
            self.satir_gir(self.bos_satir(i), self.tarih, "Gider", "Market",
                           f"ONCEDEN_{i}", str(10 + i))
        self.assertEqual(len(self.kayitlar()), 4)

        farkli_ay = f"05.01.{self.bugun.year}" if self.bugun.month != 1 else f"05.02.{self.bugun.year}"
        # Yapıştırmayı VAR OLAN 1. satırın üzerinden başlat (baslangic=0 < M=4)
        ilk_r = self.app._veri_satir_sirasi[0]
        self.app._aktif_hucre_ayarla(ilk_r, 1)

        blok = "\r\n".join([
            f"{self.tarih}\tGider\tMarket\tUSTUNE_0\t100",
            f"{self.tarih}\tGider\tMarket\tUSTUNE_1\t200",
            f"{farkli_ay}\tGider\tMarket\tUSTUNE_2_AYDISI\t300",
            f"{self.tarih}\tGider\tMarket\tUSTUNE_3\t400",
        ])
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._hucre_yapistir()

        tum = self.app.db.execute(
            "SELECT aciklama, tutar FROM kayitlar ORDER BY id").fetchall()
        with open("_diag3_sonuc.txt", "w", encoding="utf-8") as f:
            f.write(f"toplam_kayit={len(tum)}\n")
            for row in tum:
                f.write(repr(row) + "\n")
        # 4 var olan satır ÜZERİNE yapıştırıldığından (yeni satır eklenmez,
        # UPDATE olur), toplam kayıt SAYISI hâlâ 4 olmalı; ama İÇERİK
        # ONCEDEN_* yerine USTUNE_* olmalı ve hiçbiri kaybolmamalı/karışmamalı.
        gercek = {ac: tt for ac, tt in tum}
        self.assertEqual(len(tum), 4, f"4 kayıt olmalı, {len(tum)} var")
        beklenen = {"USTUNE_0": 100.0, "USTUNE_1": 200.0,
                   "USTUNE_2_AYDISI": 300.0, "USTUNE_3": 400.0}
        self.assertEqual(gercek, beklenen,
                         "üzerine yapıştırmada da hiçbir satır kaybolmamalı/karışmamalı")

    def test_DIAG_yapistirmada_arada_ay_disi_satir_yenile_tetikler(self):
        """TEŞHİS: bir yapıştırma bloğunda ARA bir satırın tarihi geçerli ay/yıl
        filtresinin dışına düşerse, _satiri_kaydet o satır için self.yenile()
        çağırır (bkz. 'Kayıt Kaydedildi ... listeden kaldırıldı'). Bu, TÜM
        ızgarayı yıkıp yeniden kurar ve _veri_satir_sirasi'ni sıfırdan
        oluşturur. _hucre_yapistir döngüsü ise 'baslangic' (döngü başında BİR
        KEZ hesaplanan indeks) ile hâlâ ESKİ listeye göre pozisyon hesaplıyor
        — sonraki satırlar için YANLIŞ 'r' token'larına yazma riski var mı?"""
        farkli_ay = f"05.01.{self.bugun.year}" if self.bugun.month != 1 else f"05.02.{self.bugun.year}"
        blok = "\r\n".join([
            f"{farkli_ay}\tGider\tMarket\tay_disi\t25",       # 1. satır: ay dışı -> yenile() tetikler
            f"{self.tarih}\tGider\tKira\tay_ici_1\t100",       # 2. satır: mevcut ayda
            f"{self.tarih}\tGelir\tMaaş\tay_ici_2\t200",       # 3. satır: mevcut ayda
        ])
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        k = self.kayitlar()
        with open("_diag_sonuc.txt", "w", encoding="utf-8") as f:
            f.write(f"kayit_sayisi={len(k)}\n")
            for row in k:
                f.write(repr(row) + "\n")
        self.assertEqual(len(k), 3, k)
        aciklamalar = {r[3] for r in k}
        self.assertEqual(aciklamalar, {"ay_disi", "ay_ici_1", "ay_ici_2"})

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

    def test_IE10_buyuk_yapistirma_onay_ister_reddedilince_islenmez(self):
        """IE-10: Izgara sanallaştırma kullanmadığından çok büyük bir
        yapıştırma arayüzü dondurabilir. Blok, geçici üst sınırı aşarsa
        onay istenmeli; kullanıcı reddederse HİÇBİR satır işlenmemeli
        (Küme F'nin render kırpmasından farklı olarak burada veri kaybı
        riski olduğundan sessiz kırpma değil, onay isteniyor)."""
        import cuzdan as _c
        self.app.GORUNTULENECEK_SATIR_UST_SINIRI = 2  # testte hızlı tetiklemek için
        blok = "\r\n".join([f"{self.tarih}\tGider\tMarket\tk{i}\t{10 + i}"
                            for i in range(3)])
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)

        # setUp zaten _c.messagebox'ı SessizMesajKutusu ile değiştirmişti
        # (askyesno varsayılan True döner); burada yalnızca o TEK metodu
        # geçici olarak False dönecek şekilde değiştiriyoruz.
        sessiz = _c.messagebox
        eski_askyesno = sessiz.askyesno
        sessiz.askyesno = staticmethod(lambda *a, **kw: False)
        try:
            self.app._hucre_yapistir()
        finally:
            sessiz.askyesno = eski_askyesno

        self.assertEqual(len(self.kayitlar()), 0, "onay reddedilince hiçbir satır işlenmemeli")

    def test_IE10_buyuk_yapistirma_onaylaninca_normal_islenir(self):
        """IE-10 (devamı): kullanıcı onaylarsa büyük blok normal şekilde,
        veri kaybı olmadan işlenmeli."""
        self.app.GORUNTULENECEK_SATIR_UST_SINIRI = 2
        blok = "\r\n".join([f"{self.tarih}\tGider\tMarket\tk{i}\t{10 + i}"
                            for i in range(3)])
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)

        self.app._hucre_yapistir()  # SessizMesajKutusu.askyesno varsayılan True döner

        self.assertEqual(len(self.kayitlar()), 3, "onaylanınca tüm satırlar işlenmeli")

        # Tek Ctrl+Z tüm bloğu geri alır
        self.app._geri_al()
        self.assertEqual(len(self.kayitlar()), 0)

    def test_yapistirma_ortada_hata_hicbir_satir_kalmaz(self):
        """Kabul testi: 3 satırlık yapıştırmada 2. satırın kaydı sırasında
        beklenmeyen bir istisna çıkarsa DB'de HİÇBİR satır kalmamalı (ne
        1. satır ne 3.) — ya hepsi ya hiçbiri. Önceki davranışta her satır
        kendi commit'ini yaptığından 1. satır kalıcı olarak kaydedilip
        yarım/tutarsız bir sonuç bırakıyordu."""
        blok = "\r\n".join([
            f"{self.tarih}\tGider\tMarket\tbirinci\t25",
            f"{self.tarih}\tGider\tKira\tikinci\t50",
            f"{self.tarih}\tGelir\tMaaş\tucuncu\t75",
        ])
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)

        orijinal = self.app._satiri_kaydet
        cagri_sayaci = {"n": 0}

        def bozuk_kaydet(r):
            cagri_sayaci["n"] += 1
            if cagri_sayaci["n"] == 2:
                raise RuntimeError("simüle edilmiş beklenmeyen hata")
            return orijinal(r)

        self.app._satiri_kaydet = bozuk_kaydet
        try:
            self.app._hucre_yapistir()
        finally:
            self.app._satiri_kaydet = orijinal

        self.assertEqual(len(self.kayitlar()), 0,
                          "hata çıkınca hiçbir satır kalıcı kaydedilmemeli")
        self.assertFalse(self.app.db.in_transaction,
                          "rollback sonrası açık işlem kalmamalı")
        self.assertFalse(self.app._toplu_yazim,
                          "hata sonrası ara-commit bayrağı sıfırlanmalı")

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

    def test_S02_S33_yapistirmada_gecersiz_kategori_reddedilir(self):
        """S02/S33: Kategori hücresine pano üzerinden var olmayan bir
        kategori adı yapıştırılırsa kaydedilmemeli. Önceki davranışta
        _yapistir_hucre_degeri kategori için hiç doğrulama yapmıyordu —
        "yalnızca listeden seçilebilir" kuralı (readonly combobox) paste
        yoluyla tamamen atlatılabiliyordu."""
        blok = f"{self.tarih}\tGelir\tOlmayanKategori\t\t500"
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        self.assertEqual(len(self.kayitlar()), 0, "var olmayan kategori kaydedilmemeli")
        self.assertIn(self.bos_satir(0), self.app._gecersiz_satirlar)

    def test_S45_tur_degisince_uyumsuz_kategori_reddedilir(self):
        """S45: Bir Gelir kaydının Kategorisi ("Maaş") değiştirilmeden Tür'ü
        Gider'e çevrilirse satır kaydedilmemeli — Kategori her zaman geçerli
        Tür'ün kategori listesine ait olmalı. Önceki davranışta
        _satiri_kaydet bu eşleşmeyi hiç kontrol etmiyordu."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gelir", "Maaş", "", "500")
        self.assertEqual(len(self.kayitlar()), 1)

        self.yaz(r, 2, "Gider")  # Kategoriye dokunmadan yalnızca Tür'ü değiştir
        self.app._satiri_kaydet(r)

        self.assertEqual(self.kayitlar()[0][1], "Gelir",
                          "uyumsuz tür/kategori kombinasyonu kaydedilmemeli")
        self.assertIn(r, self.app._gecersiz_satirlar)

    def test_S15_negatif_isaretli_tutar_yapistirmasi_reddedilir(self):
        """S15/S48: Tutar hücresine yalnızca negatif işaretli bir değer
        yapıştırılırsa (örn. Excel'den dışa aktarılan bir Gider'in "-999,00"
        gösterimi) işaret sessizce silinip Gelir olarak kaydedilmemeli."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gelir", "Maaş", "", "500")

        self.app.clipboard_clear()
        self.app.clipboard_append("-999")
        self.app.update()
        self.app._aktif_hucre_ayarla(r, 5)
        self.app._hucre_yapistir()

        self.assertEqual(self.kayitlar()[0][4], 500.0,
                          "işaretli tutar reddedilip eski değer korunmalı")

    def test_S23_aciklamadaki_kontrol_karakteri_temizlenir(self):
        """S23: Panodan gelen NUL/kontrol karakterleri açıklama alanında
        olduğu gibi veritabanına yazılmamalı, sessizce temizlenmeli."""
        blok = f"{self.tarih}\tGider\tMarket\taç\x00ıklama\x07\t50"
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        self.assertEqual(len(self.kayitlar()), 1)
        aciklama = self.kayitlar()[0][3]
        self.assertNotIn("\x00", aciklama)
        self.assertNotIn("\x07", aciklama)
        self.assertEqual(aciklama, "açıklama")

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

    def test_tarih_cift_tiklayinca_bugunun_tarihi_girilir(self):
        """1) Tarih hücresine çift tıklayınca, hücrede daha önce başka bir
        tarih olsa bile günün tarihi girilmeli (varsayılan yıl/ay sekmesine
        göre değişen _varsayilan_tarih DEĞİL, gerçek bugün). Başlangıç
        tarihi bilerek AYNI ay içinde ama farklı bir gün seçildi — farklı
        aya taşan bir tarih _satiri_kaydet'te satırı filtre dışına atıp
        yenile() tetikler, bu da "r" satır konumunu geçersiz kılardı."""
        farkli_gun = 1 if self.bugun.day != 1 else 2
        baslangic = self.bugun.replace(day=farkli_gun).strftime("%d.%m.%Y")
        r = self.bos_satir()
        self.satir_gir(r, baslangic, "Gider", "Market", "", "50")
        self.assertNotEqual(self.kayitlar()[0][0], date.today().isoformat())

        self.app._tarih_cift_tikla(r, 1)
        self.assertEqual(self.app._aktif_ed["widget"].get(),
                         date.today().strftime("%d.%m.%Y"))
        self.app._editoru_bitir()
        self.assertEqual(self.kayitlar()[0][0], date.today().isoformat())

    def test_tarih_hucresine_harf_girilemez(self):
        """2) Tarih hücresine klavyeden harf/simge yazılamamalı — tuş
        düzeyinde engellenmeli (tutar hücresiyle aynı kural)."""
        r = self.bos_satir()
        self.app._hucre_ac(r, 1)
        w = self.app._aktif_ed["widget"]
        w.delete(0, "end")
        self.assertTrue(self.app._tarih_gecerli("12"))
        self.assertFalse(self.app._tarih_gecerli("12a"))
        self.assertFalse(self.app._tarih_gecerli("harf"))
        self.assertFalse(self.app._tarih_gecerli("12/07"))

    def test_tarih_hucresi_yalnizca_rakam_ve_nokta_kabul_eder(self):
        """3) Tarih hücresi yalnızca rakam ve GG.AA.YYYY ayırıcısı noktayı
        kabul eder; ara yazım değerlerine (tek nokta, iki nokta) izin
        verilmeli, üçüncü noktaya izin verilmemeli."""
        self.assertTrue(self.app._tarih_gecerli(""))
        self.assertTrue(self.app._tarih_gecerli("27"))
        self.assertTrue(self.app._tarih_gecerli("27."))
        self.assertTrue(self.app._tarih_gecerli("27.07.2026"))
        self.assertFalse(self.app._tarih_gecerli("27.07.20.26"))

    def test_sacma_yil_reddedilir(self):
        """4) 1900 ya da 2100 gibi makul olmayan bir yıl girilirse satır
        reddedilmeli — biçim doğru olsa bile."""
        r = self.bos_satir()
        self.satir_gir(r, "01.01.1900", "Gider", "Market", "", "50")
        self.assertEqual(len(self.kayitlar()), 0, "1900 yılı reddedilmeli")
        self.assertIn(r, self.app._gecersiz_satirlar)

        self.yaz(r, 1, "01.01.2100")
        self.app._satiri_kaydet(r)
        self.assertEqual(len(self.kayitlar()), 0, "2100 yılı reddedilmeli")
        self.assertIn(r, self.app._gecersiz_satirlar)

        # Makul bir yıl (bugün) her zamanki gibi kabul edilmeli
        self.yaz(r, 1, self.tarih)
        self.app._satiri_kaydet(r)
        self.assertEqual(len(self.kayitlar()), 1)

    def test_gecersiz_tarih_girilince_uyari_penceresi_cikar(self):
        """Saçma sapan bir tarih (biçimsiz ya da tarih olmayan bir rakam
        grubu) girilirse pasif kırmızı işaretin YANI SIRA bir uyarı
        penceresi de çıkmalı — kullanıcı bunu gözden kaçırmamalı."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "", "50")
        self.assertEqual(len(self.diyaloglar), 0)

        # Tarih olmayan bir rakam grubu (ne gün/ay/yıl olarak ayrıştırılabilir)
        self.yaz(r, 1, "99.99.9999")
        self.app._satiri_kaydet(r)
        self.assertEqual(len(self.kayitlar()), 1, "eski değer korunmalı")
        uyarilar = [d for d in self.diyaloglar if d[0] == "warning"]
        self.assertEqual(len(uyarilar), 1, "geçersiz tarih için tam olarak bir uyarı çıkmalı")
        self.assertEqual(uyarilar[0][1], "Geçersiz Tarih")

    def test_sacma_yil_girilince_uyari_penceresi_cikar(self):
        """1900/2100 gibi biçimi doğru ama yılı saçma bir tarih de aynı
        şekilde uyarı penceresi çıkarmalı."""
        r = self.bos_satir()
        self.satir_gir(r, self.tarih, "Gider", "Market", "", "50")

        self.yaz(r, 1, "01.01.1900")
        self.app._satiri_kaydet(r)
        uyarilar = [d for d in self.diyaloglar if d[0] == "warning"]
        self.assertEqual(len(uyarilar), 1)
        self.assertIn("1900", uyarilar[0][2])

    def test_yapistirmada_gecersiz_tarih_tek_ozet_uyarida_toplanir(self):
        """Toplu yapıştırmada geçersiz tarihli satırlar için HER biri için
        ayrı bir modal pencere açılmaz (büyük bir blokta arayüzü kilitlerdi);
        bunun yerine döngü bitince tüm etkilenen ızgara satır numaralarını
        listeleyen TEK bir özet uyarı penceresi çıkar."""
        blok = f"{self.tarih}\tGider\tMarket\t\t50\r\n32.13.2026\tGider\tMarket\t\t50"
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        self.assertEqual(len(self.kayitlar()), 1, "yalnızca geçerli satır kaydedilmeli")
        uyarilar = [d for d in self.diyaloglar if d[0] == "warning"]
        self.assertEqual(len(uyarilar), 1, "tek bir özet uyarı penceresi çıkmalı")
        self.assertEqual(uyarilar[0][1], "Geçersiz Tarih")
        # 2. yapıştırılan satır, ızgarada 2 numaralı satıra denk geliyor
        self.assertIn("2", uyarilar[0][2])

    def test_yapistirmada_birden_fazla_gecersiz_tarih_numaralari_listelenir(self):
        """Birden çok satırda geçersiz tarih varsa, özet uyarı hepsinin
        ızgara satır numarasını listelemeli (kullanıcının önerdiği biçim:
        '1, 3, 7 ... numaralı kayıt(lar)da tarih bilgisi hatalı')."""
        satirlar = []
        for i in range(5):
            tarih = "32.13.2026" if i in (0, 2, 4) else self.tarih
            satirlar.append(f"{tarih}\tGider\tMarket\tk{i}\t{10 + i}")
        blok = "\r\n".join(satirlar)
        self.app.clipboard_clear()
        self.app.clipboard_append(blok)
        self.app.update()
        self.app._aktif_hucre_ayarla(self.bos_satir(0), 1)
        self.app._hucre_yapistir()

        self.assertEqual(len(self.kayitlar()), 2, "yalnızca geçerli 2 satır kaydedilmeli")
        uyarilar = [d for d in self.diyaloglar if d[0] == "warning"]
        self.assertEqual(len(uyarilar), 1, "birden çok hatalı satır için de TEK pencere çıkmalı")
        mesaj = uyarilar[0][2]
        # 1., 3. ve 5. yapıştırılan satırlar ızgarada 1, 3, 5 numaralı satırlar
        self.assertIn("1", mesaj)
        self.assertIn("3", mesaj)
        self.assertIn("5", mesaj)

    def test_bos_yeni_satirda_tarih_eksikken_uyari_cikmaz(self):
        """Yeni/boş bir satırda henüz tarih girilmemişken (kullanıcı hâlâ
        yazıyor) uyarı penceresi çıkmamalı — bu olağan bir ara durumdur."""
        r = self.bos_satir()
        self.yaz(r, 2, "Gider")
        self.yaz(r, 3, "Market")
        self.yaz(r, 5, "50")
        self.app._satiri_kaydet(r)
        self.assertEqual(len([d for d in self.diyaloglar if d[0] == "warning"]), 0)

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

    def test_E1_uygulama_acikken_geri_yukleme_bayat_dbid_birakmaz(self):
        """Küme E, öncelikli senaryo: uygulama AÇIKKEN 'Yedekten Geri Yükle'
        çalıştırılırsa ızgaradaki bellekteki dbid'ler eski (geri yüklemeden
        önceki) veritabanına ait kalabilir; geri yüklenen dosyada aynı id
        BAŞKA bir kayda ya da HİÇ kayda işaret etmiyor olabilir. _geri_yukle
        ızgarayı tamamen yeniden kurmalı (_arayuzu_yeniden_kur + yenile),
        bayat bir dbid ile üzerine yazmamalı."""
        import cuzdan as _c

        # 1) Mevcut durumda tek kayıt: X (Gelir/Maaş/100)
        self.satir_gir(self.bos_satir(), self.tarih, "Gelir", "Maaş", "", "100")
        self.assertEqual(len(self.kayitlar()), 1)

        # 2) BU haliyle (yalnızca X) bir "yedek" al — geri yüklenecek dosya bu
        yedek_yolu = os.path.join(self.gecici, "eski_durum.db")
        self.app._db_yedekle_dosyaya(yedek_yolu)

        # 3) Canlı veritabanına İKİNCİ bir kayıt ekle: Y (Gider/Market/50).
        #    Yedekte Y YOK — restore sonrası ekranda yalnızca X kalmalı.
        self.satir_gir(self.bos_satir(1), self.tarih, "Gider", "Market", "", "50")
        self.assertEqual(len(self.kayitlar()), 2)

        # 4) Dosya diyaloğunu sahte yedeğe yönlendirip geri yüklemeyi çalıştır
        eski_fd = _c.filedialog

        class SahteAcDiyalogu:
            @staticmethod
            def askopenfilename(**kw):
                return yedek_yolu

        _c.filedialog = SahteAcDiyalogu
        try:
            self.app._geri_yukle()
        finally:
            _c.filedialog = eski_fd

        # 5) Ekran ve DB birebir "yalnızca X" olmalı — Y'nin hayaleti kalmamalı
        kayitlar = self.kayitlar()
        self.assertEqual(len(kayitlar), 1, "geri yükleme sonrası yalnızca yedekteki kayıt olmalı")
        self.assertEqual(kayitlar[0][2], "Maaş")

        gorunur_satirlar = [r for r in self.app._veri_satir_sirasi
                            if self.app.satir_dbid.get(r) is not None]
        self.assertEqual(len(gorunur_satirlar), 1,
                         "ızgarada da yalnızca 1 gerçek kayıt görünmeli (bayat satır kalmamalı)")
        r = gorunur_satirlar[0]
        self.assertEqual(self.app._hucre_metni_al(3, self.app.hucre[(r, 3)].cget("text")),
                         "Maaş", "ızgara restore sonrası DB'deki güncel içeriği göstermeli")

        # 6) Asıl risk: bu satırı DÜZENLEMEK doğru (yeni) dbid'e mi yazıyor?
        #    Bayat bir dbid olsaydı ya var olmayan id'ye UPDATE (sessiz no-op /
        #    hata) ya da başka bir kayda çarpma riski olurdu.
        self.yaz(r, 5, "999")
        self.app._satiri_kaydet(r)
        kayitlar = self.kayitlar()
        self.assertEqual(len(kayitlar), 1, "düzenleme yeni kayıt DUPLICATE etmemeli")
        self.assertEqual(kayitlar[0][4], 999.0, "düzenleme doğru (yeni) dbid'e yazılmalı")


@unittest.skipUnless(EKRAN_VAR, "Tk ekranı yok")
class KurtarmaModuTest(unittest.TestCase):
    """_kurtarma_modu_baslat, Cuzdan sınıfından tamamen bağımsız kendi
    tk.Tk()'sini açıp mainloop'a girer (bkz. cuzdan.py). Gerçek mainloop bir
    düğme tıklanana kadar bloke eder; testler bunun yerine, istenen düğmenin
    komutunu doğrudan çağırıp hemen dönen sahte bir mainloop ile tetikler."""

    def setUp(self):
        self.gecici = tempfile.mkdtemp(prefix="cuzdan_kurtarma_test_")
        self.eski_appdata = os.environ.get("APPDATA")
        os.environ["APPDATA"] = self.gecici  # yedek_klasoru() bunu okuyor
        self._acik_pencereler = []

    def tearDown(self):
        for kok in self._acik_pencereler:
            try:
                kok.destroy()
            except Exception:
                pass
        if self.eski_appdata is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = self.eski_appdata
        shutil.rmtree(self.gecici, ignore_errors=True)

    def _yedek_dosyasi_olustur(self, ad, gecerli=True):
        import sqlite3
        yedek_klasoru_yolu = os.path.join(self.gecici, "Cuzdan", "yedekler")
        os.makedirs(yedek_klasoru_yolu, exist_ok=True)
        yol = os.path.join(yedek_klasoru_yolu, ad)
        if gecerli:
            db = sqlite3.connect(yol)
            db.execute("CREATE TABLE kayitlar (id INTEGER PRIMARY KEY, tarih TEXT)")
            db.execute("INSERT INTO kayitlar (tarih) VALUES ('2026-01-01')")
            db.commit()
            db.close()
        else:
            with open(yol, "wb") as f:
                f.write(b"bu gecerli bir sqlite dosyasi degil")
        return yol

    def _kurtarma_modunu_calistir(self, veri_yol, buton_metni):
        """Kurtarma penceresini açar, istenen düğmeyi tıklar, (devam, kok) döner."""
        import cuzdan as _c

        def sahte_mainloop(kok_self):
            self._acik_pencereler.append(kok_self)
            hedef = None
            for cerceve in kok_self.winfo_children():
                for w in getattr(cerceve, "winfo_children", lambda: [])():
                    if isinstance(w, _c.tk.Button) and w.cget("text") == buton_metni:
                        hedef = w
            if hedef is None:
                raise AssertionError(f"'{buton_metni}' düğmesi bulunamadı")
            hedef.invoke()

        orijinal = _c.tk.Tk.mainloop
        _c.tk.Tk.mainloop = sahte_mainloop
        try:
            devam = _c._kurtarma_modu_baslat(veri_yol, "test gerekçesi", None)
        finally:
            _c.tk.Tk.mainloop = orijinal
        return devam

    def test_E2_gecerli_yedek_secilince_geri_yuklenir_ve_quick_check_gecer(self):
        """E2/E4: Kurtarma Modu'nda geçerli bir yedek seçip 'Seçili Yedeği
        Geri Yükle'ye basınca dosya hedefe kopyalanmalı (devam=True). Bu,
        aynı zamanda 'geri yüklenen yedek quick_check'ten geçiyor' koşulunu
        da kanıtlıyor: geri_yukle() kopyalamadan ÖNCE seçili dosyada
        PRAGMA quick_check çalıştırıyor (bkz. cuzdan.py:_kurtarma_modu_baslat)."""
        import sqlite3
        self._yedek_dosyasi_olustur("cuzdan_20260101_120000.db")
        veri_yol = os.path.join(self.gecici, "cuzdan.db")

        devam = self._kurtarma_modunu_calistir(veri_yol, "Seçili Yedeği Geri Yükle")

        self.assertTrue(devam, "geçerli bir yedek seçilince devam=True dönmeli")
        self.assertTrue(os.path.exists(veri_yol), "seçili yedek hedefe kopyalanmalı")
        kopya = sqlite3.connect(veri_yol)
        try:
            n = kopya.execute("SELECT COUNT(*) FROM kayitlar").fetchone()[0]
        finally:
            kopya.close()
        self.assertEqual(n, 1)

    def test_E4_bozuk_yedek_secilince_reddedilir(self):
        """E4: Geri yüklenmek istenen yedeğin KENDİSİ de bozuksa (quick_check
        başarısız), kopyalanmamalı — kullanıcı bozuk bir yedekle bozuk bir
        yedeği değiştirmiş olmamalı."""
        self._yedek_dosyasi_olustur("cuzdan_20260101_120000.db", gecerli=False)
        veri_yol = os.path.join(self.gecici, "cuzdan.db")

        devam = self._kurtarma_modunu_calistir(veri_yol, "Seçili Yedeği Geri Yükle")

        self.assertFalse(devam, "bozuk yedek seçilince devam=True DÖNMEMELİ")
        self.assertFalse(os.path.exists(veri_yol), "bozuk yedek hedefe kopyalanmamalı")

    def test_hic_yedek_yokken_bos_baslama_secilebilir(self):
        """Hiç yedek yoksa liste devre dışı kalır ama 'Boş Veritabanıyla
        Başla' yine de devam=True döndürüp uygulamanın açılmasına izin
        vermeli — kullanıcı sonsuza dek kilitli kalmamalı."""
        import cuzdan as _c
        veri_yol = os.path.join(self.gecici, "cuzdan.db")
        eski_askyesno = _c.messagebox.askyesno
        _c.messagebox.askyesno = staticmethod(lambda *a, **kw: True)
        try:
            devam = self._kurtarma_modunu_calistir(veri_yol, "Boş Veritabanıyla Başla")
        finally:
            _c.messagebox.askyesno = eski_askyesno

        self.assertTrue(devam)
        self.assertFalse(os.path.exists(veri_yol), "boş başlangıçta bir dosya kopyalanmamalı")


if __name__ == "__main__":
    unittest.main()
