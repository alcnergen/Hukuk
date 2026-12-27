import hashlib
import json
from datetime import date, datetime

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.forms import SetPasswordForm
from django.core.files.base import File
from django.core.files.temp import NamedTemporaryFile
from django.db import transaction
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from .guvenlik import yaz
from .imza import gecerli
from .models import Belge, Hesap, Kayit, Musteri

DURUM_SINIRI = 20 * 1024 ** 2


@require_GET
def genel(istek):
    m, bugun = istek.user.musteri, timezone.localdate().isoformat()
    return render(istek, "portal/genel.html", {"p": {
        "ad": m.ad, "belgeler": Belge.objects.gorunur(istek.user),
        "akislar": [a for a in m.akislar if a["bitis"] >= bugun]}})


def _ver(istek, kimlik, indir):
    b = get_object_or_404(Belge.objects.gorunur(istek.user), pk=kimlik)
    if indir and not b.indirilebilir:
        yaz(istek, "INDIRME_RED", b.baslik)
        return HttpResponse("Bu belge indirmeye kapalı.", status=403, content_type="text/plain; charset=utf-8")
    yaz(istek, "INDIRME" if indir else "GORUNTULEME", b.baslik)
    return FileResponse(b.dosya.open("rb"), as_attachment=indir, content_type="application/pdf",
                        filename=f"{b.baslik}.pdf")


@require_GET
def belge(istek, kimlik):
    return _ver(istek, kimlik, False)


@require_GET
def belge_indir(istek, kimlik):
    return _ver(istek, kimlik, True)


@sensitive_post_parameters()
def davet(istek, anahtar):
    """Tek kullanımlık bağlantı: kişi şifresini kendisi belirler; şirket şifreyi hiç görmez."""
    kosul = {"davet": hashlib.sha256(anahtar.encode()).hexdigest(), "davet_kullanildi": False, "is_active": True,
             "davet_bitis__gt": timezone.now()}
    with transaction.atomic():
        h = Hesap.objects.select_for_update().filter(**kosul).first()
        if h is None:
            return render(istek, "portal/davet.html", {"form": None}, status=404)
        form = SetPasswordForm(h, istek.POST if istek.method == "POST" else None)
        if istek.method == "POST" and form.is_valid():
            h.davet_kullanildi = True
            form.save()
            yaz(istek, "SIFRE_BELIRLEME", hesap=h)
            messages.success(istek, "Şifreniz kaydedildi. Şimdi giriş yapın; ardından telefon doğrulamasını kuracaksınız.")
            return redirect("two_factor:login")
    return render(istek, "portal/davet.html", {"form": form, "h": h})


@require_GET
def saglik(istek):
    Musteri.objects.exists()
    return HttpResponse("tamam")


# --- Ana sistemden gelen aktarım. Kullanıcı oturumu değil, istek imzası denetlenir. ---

def _govde(istek):
    """İmzası ve özeti doğru JSON gövde; değilse None."""
    ozet = gecerli(settings.PORTAL_ANAHTAR, istek)
    if ozet is None or int(istek.META.get("CONTENT_LENGTH") or 0) > DURUM_SINIRI:
        return None
    ham = istek.read(DURUM_SINIRI)
    return json.loads(ham) if hashlib.sha256(ham).hexdigest() == ozet else None


@csrf_exempt
@require_POST
def aktarim_durum(istek):
    """Bir müşterinin portaldaki hâlini, gönderilen hâle birebir eşitler."""
    d = _govde(istek)
    if d is None:
        return HttpResponse(status=403)
    silinecek = []
    with transaction.atomic():
        Musteri.objects.get_or_create(no=d["musteri"], defaults={"ad": d["ad"]})
        m = Musteri.objects.select_for_update().get(no=d["musteri"])
        if d["surum"] <= m.surum:
            return JsonResponse({"hata": "eski sürüm"}, status=409)
        m.ad, m.akislar, m.surum = d["ad"], d["akislar"], d["surum"]
        m.save()
        for g in d["hesaplar"]:
            # Ana sistem yedekten dönmüşse aynı kişi yeni kimlikle gelebilir; ana sistemin kaydı esastır.
            Hesap.objects.filter(eposta=g["eposta"]).exclude(id=g["id"]).delete()
            h, _ = Hesap.objects.get_or_create(id=g["id"], defaults={
                "musteri": m, "ad": g["ad"], "eposta": g["eposta"], "password": "!"})
            if h.musteri_id != m.no:
                raise ValueError("Hesap başka müşteriye ait")
            h.ad, h.eposta, h.is_active = g["ad"], g["eposta"], True
            if h.davet != g["davet"]:  # yeni davet eski şifreyi ve telefonu geçersiz kılar, açık oturumu kapatır
                h.davet, h.davet_bitis, h.davet_kullanildi = g["davet"], datetime.fromisoformat(g["davet_bitis"]), False
                h.set_unusable_password()
                TOTPDevice.objects.filter(user=h).delete()
                StaticDevice.objects.filter(user=h).delete()
            h.save()
        Hesap.objects.filter(musteri=m).exclude(id__in=[g["id"] for g in d["hesaplar"]]).update(is_active=False)
        for g in d["belgeler"]:
            b = Belge.objects.filter(id=g["id"]).first() or Belge(id=g["id"], musteri=m)
            if b.musteri_id != m.no:
                raise ValueError("Belge başka müşteriye ait")
            if b.sha256 != g["sha256"]:
                if b.dosya:
                    silinecek.append(b.dosya)
                b.dosya, b.sha256, b.hazir = "", g["sha256"], False
            b.baslik, b.tur, b.indirilebilir = g["baslik"], g["tur"], g["indirilebilir"]
            b.tarih = date.fromisoformat(g["tarih"]) if g["tarih"] else None
            b.bitis = date.fromisoformat(g["bitis"])
            b.save()
        kalkan = Belge.objects.filter(musteri=m).exclude(id__in=[g["id"] for g in d["belgeler"]])
        silinecek += [b.dosya for b in kalkan if b.dosya]
        kalkan.delete()
    for f in silinecek:
        f.storage.delete(f.name)
    return JsonResponse({"eksik": [str(i) for i in Belge.objects.filter(musteri=m, hazir=False)
                                   .values_list("id", flat=True)]})


@csrf_exempt
@require_POST
def aktarim_belge(istek, kimlik):
    ozet = gecerli(settings.PORTAL_ANAHTAR, istek)
    if ozet is None:
        return HttpResponse(status=403)
    b = get_object_or_404(Belge, pk=kimlik, sha256=ozet)
    if b.hazir:
        return HttpResponse(status=204)
    h = hashlib.sha256()
    with NamedTemporaryFile() as t:
        while parca := istek.read(1024 * 1024):
            h.update(parca)
            t.write(parca)
        if h.hexdigest() != ozet:
            return HttpResponse(status=400)
        t.seek(0)
        ad = b.dosya.storage.save(f"{b.id.hex[:2]}/{b.id}.pdf", File(t))
    # Aktarım sürerken paylaşım kaldırılmış veya değişmişse dosya geride kalmaz.
    if not Belge.objects.filter(pk=b.pk, sha256=ozet, hazir=False).update(dosya=ad, hazir=True):
        b.dosya.storage.delete(ad)
        return HttpResponse(status=409)
    return HttpResponse(status=204)


@csrf_exempt
@require_POST
def aktarim_kayitlar(istek):
    d = _govde(istek)
    if d is None:
        return HttpResponse(status=403)
    Kayit.objects.filter(id__in=d["alinan"]).update(aktarildi=True)
    yeni = Kayit.objects.filter(aktarildi=False, musteri_no__isnull=False).order_by("zaman")[:500]
    return JsonResponse({"kayitlar": [
        {"id": k.id, "zaman": k.zaman, "eylem": k.eylem, "eposta": k.eposta, "musteri": k.musteri_no,
         "nesne": k.nesne, "ip": k.ip} for k in yeni]})
