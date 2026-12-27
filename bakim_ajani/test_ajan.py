import http.server
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import ajan

BURASI = Path(__file__).parent


class Temel(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.k = Path(t.name)

    def ayar(self, kontrol, **ek):
        return {"genel": {"durum_klasoru": str(self.k / "d")}, "kontrol": [kontrol], **ek}


class Kontroller(Temel):
    def test_disk_esikleri(self):
        for used, beklenen in ((50, ajan.TAMAM), (80, ajan.UYARI), (95, ajan.KRITIK)):
            with mock.patch("ajan.shutil.disk_usage", return_value=mock.Mock(used=used, free=100 - used)):
                self.assertEqual(ajan.k_disk({"yol": "/", "uyari": 75, "kritik": 90})[0], beklenen)

    def test_yedek(self):
        k = {"yol": self.k, "desen": "*.dump", "en_az_bayt": 3, "uyari": 26, "kritik": 50}
        self.assertEqual(ajan.k_yedek(k)[0], ajan.KRITIK)
        f = self.k / "a.dump"
        f.write_text("x")
        self.assertEqual(ajan.k_yedek(k)[0], ajan.KRITIK)
        f.write_text("yeterli")
        for saat, beklenen in ((1, ajan.TAMAM), (30, ajan.UYARI), (60, ajan.KRITIK)):
            os.utime(f, (time.time() - saat * 3600,) * 2)
            self.assertEqual(ajan.k_yedek(k)[0], beklenen)

    def test_tls_kalan_gun(self):
        for gun, beklenen in ((60, ajan.TAMAM), (10, ajan.UYARI), (3, ajan.KRITIK)):
            with mock.patch("ajan.socket.create_connection"), \
                 mock.patch("ajan.ssl.create_default_context"), \
                 mock.patch("ajan.ssl.cert_time_to_seconds", return_value=time.time() + gun * 86400):
                self.assertEqual(ajan.k_tls({"sunucu": "x", "uyari": 21, "kritik": 7})[0], beklenen)

    def test_sayi_ve_bozuk_kontrol(self):
        k = {"tur": "sayi", "komut": ["echo", "7"], "uyari": 5, "kritik": 10}
        self.assertEqual(ajan.kontrol_et(k)[0], ajan.UYARI)
        self.assertEqual(ajan.kontrol_et({**k, "komut": ["echo", "abc"]})[0], ajan.KRITIK)
        self.assertEqual(ajan.kontrol_et({**k, "komut": ["/yok/boyle"]})[0], ajan.KRITIK)


class Akis(Temel):
    BOZUK = {"ad": "x", "tur": "komut", "komut": ["false"]}

    def tur(self, ayar, simdi):
        with mock.patch("ajan.bildir") as b:
            ajan.calistir(ayar, simdi)
        return b.call_count

    def test_bildirim_bir_kez_hatirlatma_ve_duzelme(self):
        a = self.ayar(dict(self.BOZUK))
        self.assertEqual([self.tur(a, t) for t in (1, 2, 3)], [0, 1, 0])
        self.assertEqual(self.tur(a, 2 + 12 * 3600), 1)
        a["kontrol"][0]["komut"] = ["true"]
        self.assertEqual([self.tur(a, t) for t in (50000, 50001, 50002)], [0, 1, 0])

    def test_gonderilemeyen_bildirim_yeniden_denenir_ve_sinyal_kesilir(self):
        a = self.ayar(dict(self.BOZUK))
        a["genel"] |= {"bildirim_esigi": 1, "yasam_sinyali_url": "http://x"}
        with mock.patch("ajan.bildir", side_effect=OSError), \
             mock.patch("ajan.urllib.request.urlopen") as u:
            self.assertFalse(ajan.calistir(a, 1)[1])
            u.assert_not_called()
        self.assertEqual(self.tur({**a, "genel": {**a["genel"], "yasam_sinyali_url": ""}}, 2), 1)

    def test_onarim_sinirlari(self):
        a = self.ayar({**self.BOZUK, "servis": "s.service"},
                      onarim={"acik": True, "izinli_servisler": ["s.service"]})
        with mock.patch("ajan.kontrol_et", return_value=(ajan.KRITIK, "")), \
             mock.patch("ajan.subprocess.run", return_value=mock.Mock(returncode=0)) as r:
            sayilar = []
            for dk in (1, 2, 3, 4, 40, 80, 120):
                self.tur(a, dk * 60)
                sayilar.append(r.call_count)
            self.assertEqual(sayilar, [0, 0, 1, 1, 2, 2, 2])
            a["onarim"]["acik"] = False
            self.tur(a, 5 * 86400)
            self.assertEqual(r.call_count, 2)

    def test_yasam_sinyali_gercek_sunucuya_gider(self):
        gelen = []

        class S(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                gelen.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        s = http.server.HTTPServer(("127.0.0.1", 0), S)
        self.addCleanup(s.server_close)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.shutdown)
        a = self.ayar({"ad": "x", "tur": "tcp", "sunucu": "127.0.0.1", "port": s.server_port})
        a["genel"]["yasam_sinyali_url"] = f"http://127.0.0.1:{s.server_port}/ping"
        satirlar, saglikli = ajan.calistir(a)
        self.assertTrue(saglikli)
        self.assertIn("TAMAM", satirlar[0])
        self.assertEqual(gelen, ["/ping"])


class Ayar(Temel):
    def test_ornek_gecerli(self):
        ajan.ayar_oku(BURASI / "ayar.ornek.toml")

    def test_hatali_ayarlar_reddedilir(self):
        f = self.k / "a.toml"
        for metin in ("", '[[kontrol]]\nad="a"\ntur="yok"', '[[kontrol]]\nad="a"\ntur="disk"',
                      '[[kontrol]]\nad="a"\ntur="komut"\nkomut=["true"]\nservis="sshd.service"'):
            f.write_text(metin)
            with self.assertRaises(ValueError):
                ajan.ayar_oku(f)


if __name__ == "__main__":
    unittest.main()
