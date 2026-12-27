#!/usr/bin/env python3
"""Dijital arşiv bakım ajanı.

Tek çalıştırmada ayar dosyasındaki kontrolleri yapar, durum değişince haber
verir ve (açıksa) yalnızca izinli servisleri yeniden başlatır. Belge içeriğine
erişmez, dosya silmez. Python 3.11+ dışında bağımlılığı yoktur.
"""
import argparse
import json
import os
import shutil
import smtplib
import socket
import ssl
import subprocess
import sys
import time
import tomllib
import urllib.request
from email.message import EmailMessage
from pathlib import Path

TAMAM, UYARI, KRITIK = "TAMAM", "UYARI", "KRITIK"
SAAT, GUN = 3600, 86400


def esik(deger, uyari, kritik):
    """Büyüdükçe kötüleşen değer için seviye."""
    return KRITIK if deger >= kritik else UYARI if deger >= uyari else TAMAM


def k_disk(k):
    d = shutil.disk_usage(k["yol"])
    yuzde = 100 * d.used / (d.used + d.free)
    return esik(yuzde, k["uyari"], k["kritik"]), f"%{yuzde:.0f} dolu"


def k_yedek(k):
    """Klasördeki en yeni yedeğin yaşı ve boyutu."""
    dosyalar = [p.stat() for p in Path(k["yol"]).glob(k["desen"]) if p.is_file()]
    if not dosyalar:
        return KRITIK, "hiç yedek bulunamadı"
    son = max(dosyalar, key=lambda s: s.st_mtime)
    if son.st_size < k.get("en_az_bayt", 1):
        return KRITIK, f"son yedek çok küçük ({son.st_size} bayt)"
    yas = (time.time() - son.st_mtime) / SAAT
    return esik(yas, k["uyari"], k["kritik"]), f"son yedek {yas:.1f} saat önce"


def k_http(k):
    with urllib.request.urlopen(k["url"], timeout=k.get("zaman_asimi", 10)) as y:
        return TAMAM, f"HTTP {y.status}"


def k_tcp(k):
    with socket.create_connection((k["sunucu"], k["port"]), k.get("zaman_asimi", 5)):
        return TAMAM, "bağlantı kuruldu"


def k_tls(k):
    adres = (k["sunucu"], k.get("port", 443))
    with socket.create_connection(adres, 10) as s:
        with ssl.create_default_context().wrap_socket(s, server_hostname=adres[0]) as t:
            bitis = ssl.cert_time_to_seconds(t.getpeercert()["notAfter"])
    kalan = (bitis - time.time()) / GUN
    return esik(-kalan, -k["uyari"], -k["kritik"]), f"sertifikaya {kalan:.0f} gün kaldı"


def _calistir(k):
    # Kabuk kullanılmaz; çıktı bildirime konmaz (hassas bilgi içerebilir).
    return subprocess.run(k["komut"], capture_output=True, text=True,
                          timeout=k.get("zaman_asimi", 60))


def k_komut(k):
    kod = _calistir(k).returncode
    return (TAMAM if kod == 0 else KRITIK), f"çıkış kodu {kod}"


def k_sayi(k):
    s = _calistir(k)
    if s.returncode:
        return KRITIK, f"ölçüm alınamadı, çıkış kodu {s.returncode}"
    try:
        deger = float(s.stdout.strip())
    except ValueError:
        return KRITIK, "ölçüm sayı değil"
    return esik(deger, k["uyari"], k["kritik"]), f"değer {deger:g}"


# tür -> (işlev, zorunlu alanlar)
TURLER = {
    "disk": (k_disk, {"yol", "uyari", "kritik"}),
    "yedek": (k_yedek, {"yol", "desen", "uyari", "kritik"}),
    "http": (k_http, {"url"}),
    "tcp": (k_tcp, {"sunucu", "port"}),
    "tls": (k_tls, {"sunucu", "uyari", "kritik"}),
    "komut": (k_komut, {"komut"}),
    "sayi": (k_sayi, {"komut", "uyari", "kritik"}),
}


def ayar_oku(yol):
    ayar = tomllib.loads(Path(yol).read_text(encoding="utf-8"))
    izinli = set(ayar.get("onarim", {}).get("izinli_servisler", []))
    adlar = set()
    if not ayar.get("kontrol"):
        raise ValueError("en az bir [[kontrol]] gerekli")
    for k in ayar["kontrol"]:
        ad, tur = k.get("ad"), k.get("tur")
        if not ad or ad in adlar:
            raise ValueError(f"kontrol adı eksik veya yinelenmiş: {ad!r}")
        adlar.add(ad)
        if tur not in TURLER:
            raise ValueError(f"{ad}: bilinmeyen tür {tur!r}")
        if eksik := TURLER[tur][1] - k.keys():
            raise ValueError(f"{ad}: eksik alanlar {sorted(eksik)}")
        if "servis" in k and k["servis"] not in izinli:
            raise ValueError(f"{ad}: {k['servis']!r} izinli_servisler içinde değil")
    return ayar


def kontrol_et(k):
    try:
        return TURLER[k["tur"]][0](k)
    except Exception as h:  # bozuk bir kontrol diğerlerini durdurmamalı
        return KRITIK, f"kontrol başarısız: {type(h).__name__}"


def onar(k, d, ayar, simdi):
    """Koşullar uygunsa servisi yeniden başlatır; yapılanı metin olarak döner."""
    o = ayar.get("onarim", {})
    if not (o.get("acik", False) and "servis" in k and d["seviye"] == KRITIK
            and d["ardisik"] >= o.get("ardisik_hata", 3)):
        return None
    d["onarimlar"] = [t for t in d["onarimlar"] if simdi - t < GUN]
    if len(d["onarimlar"]) >= o.get("gunluk_sinir", 2):
        return None
    if d["onarimlar"] and simdi - d["onarimlar"][-1] < o.get("bekleme_dakika", 30) * 60:
        return None
    d["onarimlar"].append(simdi)
    try:
        kod = subprocess.run(["systemctl", "--no-ask-password", "restart", k["servis"]],
                             capture_output=True, timeout=120).returncode
    except (OSError, subprocess.SubprocessError) as h:
        return f"{k['servis']} yeniden başlatılamadı ({type(h).__name__})"
    return f"{k['servis']} yeniden " + ("başlatıldı" if kod == 0 else f"başlatılamadı (kod {kod})")


def bildir(ayar, konu, metin):
    e = ayar.get("eposta")
    if not e:
        print(f"{konu}\n{metin}")
        return
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = konu, e["gonderen"], ", ".join(e["alicilar"])
    m.set_content(metin)
    with smtplib.SMTP(e["sunucu"], e.get("port", 587), timeout=20) as s:
        s.starttls(context=ssl.create_default_context())
        if e.get("kullanici"):
            s.login(e["kullanici"], os.environ["BAKIM_SMTP_SIFRE"])
        s.send_message(m)


def durum_oku(yol):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError:
        yol.replace(yol.with_suffix(".bozuk"))
        return {}


def durum_yaz(yol, durum):
    gecici = yol.with_suffix(".yeni")
    gecici.write_text(json.dumps(durum, ensure_ascii=False, indent=1), encoding="utf-8")
    gecici.replace(yol)


def calistir(ayar, simdi=None):
    simdi = simdi or time.time()
    g = ayar.get("genel", {})
    klasor = Path(g.get("durum_klasoru", "."))
    klasor.mkdir(parents=True, exist_ok=True)
    durum_yolu = klasor / "durum.json"
    eski, durum, haberler, satirlar = durum_oku(durum_yolu), {}, [], []

    for k in ayar["kontrol"]:
        seviye, ayrinti = kontrol_et(k)
        d = eski.get(k["ad"]) or {"seviye": None, "ardisik": 0, "bildirilen": TAMAM,
                                  "bildirim_zamani": 0, "onarimlar": []}
        d["ardisik"] = d["ardisik"] + 1 if d["seviye"] == seviye else 1
        d["seviye"] = seviye
        durum[k["ad"]] = d
        onarim = onar(k, d, ayar, simdi)
        degisti = d["ardisik"] >= g.get("bildirim_esigi", 2) and seviye != d["bildirilen"]
        hatirlat = (seviye != TAMAM and seviye == d["bildirilen"]
                    and simdi - d["bildirim_zamani"] >= g.get("hatirlatma_saat", 12) * SAAT)
        metin = f"[{seviye}] {k['ad']}: {ayrinti}" + (f" | {onarim}" if onarim else "")
        satirlar.append(metin)
        if degisti or hatirlat or onarim:
            haberler.append((d, seviye, metin, degisti or hatirlat))

    # Onarım sayacı bildirimden önce diske yazılır; çökme sınırı sıfırlamamalı.
    durum_yaz(durum_yolu, durum)
    with open(klasor / "gunluk.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"zaman": simdi, "sonuc": satirlar}, ensure_ascii=False) + "\n")

    saglikli = True
    if haberler:
        try:
            bildir(ayar, f"Arşiv bakım: {len(haberler)} bildirim",
                   "\n".join(h[2] for h in haberler))
            for d, seviye, _, kaydet in haberler:
                if kaydet:
                    d["bildirilen"], d["bildirim_zamani"] = seviye, simdi
            durum_yaz(durum_yolu, durum)
        except Exception as h:  # işaretlenmediği için sonraki turda yeniden denenir
            print(f"Bildirim gönderilemedi: {type(h).__name__}", file=sys.stderr)
            saglikli = False

    # Sinyal "ajan yaşıyor ve haber verebiliyor" demektir. Dışarıdaki izleyici
    # sinyal kesilince alarm verir; böylece şirket tamamen çökse de fark edilir.
    if saglikli and (url := g.get("yasam_sinyali_url")):
        try:
            urllib.request.urlopen(url, timeout=10).close()
        except Exception as h:
            print(f"Yaşam sinyali gönderilemedi: {type(h).__name__}", file=sys.stderr)
            saglikli = False
    return satirlar, saglikli


def main():
    p = argparse.ArgumentParser(description="Dijital arşiv bakım ajanı")
    p.add_argument("ayar")
    p.add_argument("--dogrula", action="store_true", help="yalnızca ayar dosyasını denetle")
    a = p.parse_args()
    try:
        ayar = ayar_oku(a.ayar)
    except (OSError, ValueError) as h:
        sys.exit(f"Ayar hatası: {h}")
    if a.dogrula:
        print("Ayar dosyası geçerli.")
        return
    satirlar, saglikli = calistir(ayar)
    print("\n".join(satirlar))
    sys.exit(0 if saglikli else 1)


if __name__ == "__main__":
    main()
