import hashlib
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST

from . import akis, aktar
from . import arama as motor
from . import denetim as iz
from . import kapak as kapaklar
from . import paylasim
from .forms import AkisForm, AramaForm, BelgeForm, KapakForm, PortalHesapForm, TutanakForm, YuklemeForm
from .iller import IL_SECENEK
from .metin import kucult
from .models import (Akis, Belge, BelgeTuru, Denetim, Dosya, IsciNabzi, Kapak, Musteri, MusteriAktarim, Paylasim,
                     PortalErisimi, PortalHesabi, Rol, Yukleme)
from .ozet import ozet as ozetle

IMZALAR = {b"%PDF-": ".pdf", b"\xff\xd8\xff": ".jpg", b"\x89PNG": ".png", b"II*\0": ".tif", b"MM\0*": ".tif"}


@require_GET
def genel(istek):
    """Açılış ekranı: yetkili olunan müşterilerin il ve bölge dağılımı."""
    gorur = istek.user.rol not in (Rol.SISTEM, Rol.DENETCI)
    return render(istek, "arsiv/genel.html", {"o": ozetle(istek.user) if gorur else None})


@require_GET
def arama(istek):
    form = AramaForm(istek.GET, kullanici=istek.user)
    s = form.cleaned_data if form.is_valid() else {}
    q, etiketler = s.get("q", ""), []
    metin = q
    if q and "duz" not in istek.GET:
        bulunan, kalan = motor.filtre_cikar(q)
        for alan, deger in bulunan.items():
            if not s.get(alan):
                s[alan] = deger
                etiketler.append(f"{form.fields[alan].label}: {deger}")
        if etiketler:
            metin = kalan
    if s.get("esas_no"):
        s["esas_no"] = s["esas_no"].strip()
    aranan = {k: v for k, v in s.items() if v}
    sayfa = None
    if aranan:
        belgeler = motor.ara(istek.user, **{**aranan, "q": metin})
        sayfa = Paginator(belgeler, 20).get_page(istek.GET.get("sayfa"))
        for b in sayfa:
            b.eslesen_sayfa, b.alinti = motor.alinti(b, metin)
        iz.yaz(istek, "ARAMA", sorgu={k: str(v) for k, v in aranan.items()}, sonuc=sayfa.paginator.count)
    parametre = istek.GET.copy()
    parametre.pop("sayfa", None)
    return render(istek, "arsiv/arama.html", {
        "form": form, "q": q, "sayfa": sayfa, "etiketler": etiketler, "parametre": parametre.urlencode(),
        "filtreli": any(k != "q" for k in aranan) and not etiketler,
        "son": None if aranan else Belge.objects.gorunur(istek.user).select_related("dosya__musteri", "tur")
        .order_by("-zaman")[:10]})


def _yukleyebilir(istek):
    if not istek.user.yukleyebilir:
        raise PermissionDenied


def _dosyalari_al(istek, dosya, tur, tarih, baslik=""):
    """Yüklenen dosyaları denetleyip işçi kuyruğuna koyar; alınan sayıyı döndürür."""
    alinan, dosyalar = 0, istek.FILES.getlist("dosyalar")
    for sira, f in enumerate(dosyalar, 1):
        bas = f.read(8)
        uzanti = next((u for imza, u in IMZALAR.items() if bas.startswith(imza)), None)
        f.seek(0)
        if uzanti is None:
            messages.error(istek, f"{f.name}: yalnızca PDF, JPG, PNG ve TIFF yüklenebilir.")
            continue
        if f.size > settings.YUKLEME_SINIRI:
            messages.error(istek, f"{f.name}: dosya çok büyük.")
            continue
        ozet = hashlib.sha256()
        for parca in f.chunks():
            ozet.update(parca)
        ozet = ozet.hexdigest()
        # Yalnızca kullanıcının zaten görebildiği eşleşmeler söylenir.
        if (Yukleme.objects.filter(sha256=ozet, yukleyen=istek.user).exclude(durum=Yukleme.HATA).exists()
                or Belge.objects.gorunur(istek.user).filter(sha256=ozet).exists()):
            messages.warning(istek, f"{f.name}: bu belge zaten arşivde, tekrar yüklenmedi.")
            continue
        ad = Path(f.name).name[-255:]
        if baslik:  # başlıktaki nokta ve bölü işaretleri uzantı/klasör sanılmasın
            ad = baslik.replace("/", "-") + (f" – {sira}" if len(dosyalar) > 1 else "") + uzanti
        y = Yukleme(yukleyen=istek.user, dosya=dosya, tur=tur, tarih=tarih, ad=ad, sha256=ozet)
        y.icerik.save(f"yukleme/{y.id.hex[:2]}/{y.id}{uzanti}", f, save=False)
        with transaction.atomic():
            y.save()
            iz.yaz(istek, "YUKLEME", y.id, ad=y.ad, sha256=ozet, dosya=y.dosya.no if y.dosya else "")
        alinan += 1
    if alinan:
        messages.success(istek, f"{alinan} dosya alındı. Arka planda işleniyor, beklemeniz gerekmez.")
    return alinan


def yukle(istek):
    _yukleyebilir(istek)
    form = YuklemeForm(istek.POST if istek.method == "POST" else None, kullanici=istek.user)
    if istek.method == "POST" and form.is_valid():
        s = form.cleaned_data
        if _dosyalari_al(istek, s["dosya_no"], s["tur"], s["tarih"]):
            return redirect("yuklemeler")
    return render(istek, "arsiv/yukle.html", {"form": form, "sinir_mb": settings.YUKLEME_SINIRI // 1024 ** 2})


@require_GET
def musteriler(istek):
    q, il = istek.GET.get("q", "").strip(), istek.GET.get("il", "")
    liste = Musteri.objects.gorunur(istek.user)
    if q:
        # Veritabanı i/İ ve ı/I eşlemesini Türkçe yapmaz; olası yazımlar ayrı ayrı aranır.
        kucuk = kucult(q)
        buyuk = kucuk.replace("i", "İ").upper()
        bas = " ".join(k[:1].replace("i", "İ").upper() + k[1:] for k in kucuk.split(" "))
        kosul = Q()
        for yazim in {q, kucuk, buyuk, bas}:
            kosul |= Q(ad__icontains=yazim)
        liste = liste.filter(kosul)
    if il.isdecimal():
        liste = liste.filter(il=int(il[:3]))
    parametre = istek.GET.copy()
    parametre.pop("sayfa", None)
    return render(istek, "arsiv/musteriler.html", {
        "sayfa": Paginator(liste, 50).get_page(istek.GET.get("sayfa")), "q": q, "il": il,
        "iller": [(str(p), ad) for p, ad in IL_SECENEK], "parametre": parametre.urlencode()})


def musteri(istek, kimlik):
    """Müşteri sayfası: tutanaklar, dosyalar ve tutanak ekleme."""
    m = get_object_or_404(Musteri.objects.gorunur(istek.user), pk=kimlik)
    belgeler = Belge.objects.gorunur(istek.user).filter(dosya__musteri=m)
    dosyalar = Dosya.objects.filter(pk__in=belgeler.values("dosya")) if istek.user.rol == Rol.MUHASEBE \
        else Dosya.objects.gorunur(istek.user).filter(musteri=m)
    form = akis_form = None
    if istek.user.yukleyebilir:
        akis_form = AkisForm(dosyalar=dosyalar)
        denetim_turu = BelgeTuru.objects.filter(ad="Denetim tutanağı", tutanak=True).first()
        form = TutanakForm(istek.POST if istek.method == "POST" else None, dosyalar=dosyalar,
                           initial={"tur": denetim_turu})
    if istek.method == "POST":
        _yukleyebilir(istek)
        if form.is_valid():
            s = form.cleaned_data
            dosya = s["dosya"] or m.genel_dosya(istek.user)
            if dosya is None:
                form.add_error("dosya", "Müşteri genel dosyasına yetkiniz yok. Bir dosya seçin "
                                        "veya hukuk müdüründen bu müşteri için izin isteyin.")
            elif _dosyalari_al(istek, dosya, s["tur"], s["tarih"], s["baslik"]):
                return redirect("musteri", m.pk)
    else:
        iz.yaz(istek, "MUSTERI_GORUNTULEME", m.pk)
    tutanaklar = belgeler.filter(tur__tutanak=True).select_related("dosya__musteri", "tur").order_by("-tarih", "-zaman")
    return render(istek, "arsiv/musteri.html", {
        "m": m, "form": form, "akis_form": akis_form,
        "akislar": [] if istek.user.rol == Rol.MUHASEBE else akis.diyagramlar(dosyalar, istek.user),
        "dosyalar": dosyalar.order_by("genel", "no")[:100], "belge_sayisi": belgeler.count(),
        "sayfa": Paginator(tutanaklar, 20).get_page(istek.GET.get("sayfa")), "parametre": "",
        "bekleyen": Yukleme.objects.filter(yukleyen=istek.user, dosya__in=dosyalar, tur__tutanak=True)
        .exclude(durum=Yukleme.HAZIR).count(), "sinir_mb": settings.YUKLEME_SINIRI // 1024 ** 2})


def _secimleri_kaydet(istek, m, alan, uygun):
    """Yalnızca ekranda gösterilen ve bu kullanıcının görebildiği satırlar değişir."""
    bugun = timezone.localdate()
    gosterilen, secili = set(istek.POST.getlist("satir")), set(istek.POST.getlist("goster"))
    indir, hatali, degisen = set(istek.POST.getlist("indir")), 0, 0
    with transaction.atomic():
        Musteri.objects.select_for_update().get(pk=m.pk)
        for n in uygun:
            kimlik = str(n.pk)
            if kimlik not in gosterilen:
                continue
            eski = getattr(n, "paylasim", None)
            nesne = kimlik if alan == "belge" else f"akis:{kimlik}"
            if kimlik not in secili:
                if eski:
                    eski.delete()
                    iz.yaz(istek, "PORTAL_PAYLASIM_KALDIRMA", nesne, musteri=m.pk)
                    degisen += 1
                continue
            try:
                bitis = date.fromisoformat(istek.POST.get(f"bitis_{kimlik}", ""))
            except ValueError:
                bitis = bugun + timedelta(days=paylasim.VARSAYILAN_GUN)
            if bitis < bugun:
                hatali += 1
                continue
            yeni = {"bitis": bitis, "indirilebilir": alan == "belge" and kimlik in indir}
            if eski and all(getattr(eski, a) == d for a, d in yeni.items()):
                continue
            Paylasim.objects.update_or_create(**{alan: n}, defaults={**yeni, "musteri": m, "paylasan": istek.user})
            iz.yaz(istek, "PORTAL_PAYLASIM", nesne, musteri=m.pk, bitis=str(bitis), indirilebilir=yeni["indirilebilir"])
            degisen += 1
    if hatali:
        messages.error(istek, f"{hatali} satır kaydedilmedi: erişim bitişi geçmiş bir tarih olamaz.")
    messages.success(istek, f"{degisen} seçim güncellendi." if degisen else "Seçimlerde değişiklik yok.")


def musteri_portal(istek, kimlik):
    """Müşterinin portal hesapları ve portalda neyi göreceği."""
    _mudur(istek)
    m = get_object_or_404(Musteri.objects.gorunur(istek.user), pk=kimlik)
    belgeler = paylasim.paylasilabilir_belgeler(istek.user, m)
    akislar = paylasim.paylasilabilir_akislar(Dosya.objects.gorunur(istek.user).filter(musteri=m))
    form = PortalHesapForm()
    if istek.method == "POST":
        islem = istek.POST.get("islem")
        if islem == "hesap_ekle":
            form = PortalHesapForm(istek.POST)
            if form.is_valid():
                h = form.save(commit=False)
                h.musteri = m
                with transaction.atomic():
                    baglanti = paylasim.davet_uret(h)
                    iz.yaz(istek, "PORTAL_HESAP_ACMA", h.eposta, musteri=m.pk)
                istek.session["portal_davet"] = [m.pk, h.eposta, baglanti]
                return redirect("musteri_portal", m.pk)
        elif islem in ("hesap_yenile", "hesap_kapat"):
            try:
                h = get_object_or_404(PortalHesabi, pk=istek.POST.get("hesap"), musteri=m)
            except ValidationError:
                raise Http404 from None
            with transaction.atomic():
                if islem == "hesap_kapat":
                    h.aktif = False
                    h.save()
                    messages.success(istek, f"{h.eposta} hesabı kapatıldı.")
                else:
                    istek.session["portal_davet"] = [m.pk, h.eposta, paylasim.davet_uret(h)]
                iz.yaz(istek, islem.upper().replace("HESAP", "PORTAL_HESAP"), h.eposta, musteri=m.pk)
            return redirect("musteri_portal", m.pk)
        elif islem in ("belge", "akis"):
            _secimleri_kaydet(istek, m, islem, belgeler if islem == "belge" else akislar)
            return redirect(istek.get_full_path())
    q, yalniz = istek.GET.get("q", "").strip(), "secili" in istek.GET
    liste = belgeler
    if q:
        liste = liste.filter(Q(baslik__icontains=q) | Q(tur__ad__icontains=q) | Q(dosya__no__icontains=q))
    if yalniz:
        liste = liste.filter(paylasim__isnull=False)
    davet = istek.session.get("portal_davet")
    if davet and istek.method == "GET":
        del istek.session["portal_davet"]
    durum, guncel = paylasim.guncel_mi(m)
    parametre = istek.GET.copy()
    parametre.pop("sayfa", None)
    toplam = Belge.objects.gorunur(istek.user).filter(dosya__musteri=m).count()
    uygun = belgeler.count()
    return render(istek, "arsiv/musteri_portal.html", {
        "m": m, "form": form, "hesaplar": m.portal_hesaplari.all(), "akislar": akislar, "q": q, "yalniz": yalniz,
        "sayfa": Paginator(liste, 50).get_page(istek.GET.get("sayfa")), "parametre": parametre.urlencode(),
        "davet": davet if davet and davet[0] == m.pk else None, "durum": durum, "guncel": guncel,
        "portal_var": bool(settings.PORTAL_ADRES), "kapali": toplam - uygun,
        "bugun": timezone.localdate(), "varsayilan": timezone.localdate() + timedelta(days=paylasim.VARSAYILAN_GUN),
        "erisimler": PortalErisimi.objects.filter(musteri=m).order_by("-zaman")[:20]})


@require_GET
def portal_onizleme(istek, kimlik):
    _mudur(istek)
    m = get_object_or_404(Musteri.objects.gorunur(istek.user), pk=kimlik)
    return render(istek, "arsiv/portal_onizleme.html", {"m": m, "p": paylasim.durum(m)})


@require_POST
def akis_baslat(istek, kimlik):
    _yukleyebilir(istek)
    m = get_object_or_404(Musteri.objects.gorunur(istek.user), pk=kimlik)
    form = AkisForm(istek.POST, dosyalar=Dosya.objects.gorunur(istek.user).filter(musteri=m))
    if not form.is_valid():
        messages.error(istek, "Akış başlatılamadı: listeden bir akış ve dosya seçin.")
        return redirect("musteri", m.pk)
    dosya = form.cleaned_data["akis_dosya"] or m.genel_dosya(istek.user)
    if dosya is None:
        messages.error(istek, "Müşteri genel dosyasına yetkiniz yok. Akışı bir dosya seçerek başlatın.")
        return redirect("musteri", m.pk)
    with transaction.atomic():
        a = akis.baslat(form.cleaned_data["sablon"], dosya, istek.user)
        iz.yaz(istek, "AKIS_BASLATMA", a.pk, ad=a.ad, dosya=dosya.no)
    return redirect("musteri", m.pk)


@require_POST
def akis_islem(istek, kimlik):
    _yukleyebilir(istek)
    a = get_object_or_404(Akis.objects.filter(dosya__in=Dosya.objects.gorunur(istek.user)).select_related("dosya"),
                          pk=kimlik)
    islem, sira = istek.POST.get("islem"), istek.POST.get("sira", "")
    with transaction.atomic():
        if islem == "kaldir":
            Akis.objects.select_for_update().get(pk=a.pk)
            if a.adimlar.filter(bitti__isnull=False).exists():
                messages.error(istek, "Adımı tamamlanmış akış kaldırılamaz.")
            else:
                iz.yaz(istek, "AKIS_KALDIRMA", a.pk, ad=a.ad, dosya=a.dosya.no)
                a.delete()
        elif islem in ("tamamla", "geri") and sira.isdecimal():
            adim = akis.ilerlet(a, int(sira), istek.user, geri=islem == "geri")
            if adim is None:
                messages.warning(istek, "Akış bu sırada değişmiş. Güncel durumu aşağıda görüyorsunuz.")
            else:
                iz.yaz(istek, "AKIS_ILERLEME", a.pk, islem=islem, adim=str(adim), dosya=a.dosya.no)
    return redirect("musteri", a.dosya.musteri_id)


@require_GET
def yuklemeler(istek):
    _yukleyebilir(istek)
    liste = Yukleme.objects.filter(yukleyen=istek.user).order_by("-zaman").prefetch_related("belgeler")
    sayfa = Paginator(liste, 30).get_page(istek.GET.get("sayfa"))
    gorunur = set(Belge.objects.gorunur(istek.user).filter(yukleme__in=[y.pk for y in sayfa])
                  .values_list("pk", flat=True))
    for y in sayfa:
        y.gorunenler = [b for b in y.belgeler.all() if b.pk in gorunur]
    return render(istek, "arsiv/yuklemeler.html", {"sayfa": sayfa})


@require_GET
def kontrol(istek):
    _yukleyebilir(istek)
    liste = (Belge.objects.gorunur(istek.user).filter(onayli=False, durum__in=[Belge.HAZIR, Belge.HATA])
             .select_related("dosya__musteri", "tur").order_by("zaman"))
    return render(istek, "arsiv/kontrol.html", {
        "sayfa": Paginator(liste, 30).get_page(istek.GET.get("sayfa"))})


def _belge(istek, kimlik):
    # Yetkisiz belge ile olmayan belge aynı yanıtı (404) alır.
    b = Belge.objects.gorunur(istek.user).select_related("dosya__musteri", "tur").filter(pk=kimlik).first()
    if b is None:
        iz.yaz(istek, "ERISIM_RED", kimlik, yol=istek.path)
    return b or get_object_or_404(Belge.objects.none())


def belge(istek, kimlik):
    b = _belge(istek, kimlik)
    form = None
    if istek.user.yukleyebilir:
        eski = {"dosya": b.dosya.no, "tur": str(b.tur or ""), "tarih": str(b.tarih or ""), "baslik": b.baslik}
        form = BelgeForm(istek.POST if istek.method == "POST" else None, instance=b, kullanici=istek.user)
        if istek.method == "POST" and form.is_valid():
            with transaction.atomic():
                b = form.save()
                motor.meta_guncelle(Belge.objects.filter(pk=b.pk))
                yeni = {"dosya": b.dosya.no, "tur": str(b.tur), "tarih": str(b.tarih or ""), "baslik": b.baslik}
                iz.yaz(istek, "BELGE_DUZENLEME", b.pk,
                       degisen={k: [eski[k], yeni[k]] for k in eski if eski[k] != yeni[k]})
            sirada = (Belge.objects.gorunur(istek.user).filter(onayli=False, durum=Belge.HAZIR)
                      .order_by("zaman").first()) if "sonraki" in istek.POST else None
            messages.success(istek, "Kaydedildi.")
            return redirect("belge", sirada.pk) if sirada else redirect(
                "kontrol" if "sonraki" in istek.POST else istek.path)
    elif istek.method == "POST":
        raise PermissionDenied
    return render(istek, "arsiv/belge.html", {"b": b, "form": form})


@require_GET
@never_cache
@xframe_options_sameorigin
def belge_pdf(istek, kimlik):
    b = _belge(istek, kimlik)
    if not b.aranabilir:
        return HttpResponse("Belge henüz işleniyor.", content_type="text/plain; charset=utf-8")
    iz.yaz(istek, "GORUNTULEME", b.pk, dosya=b.dosya.no)
    return FileResponse(b.aranabilir.open("rb"), content_type="application/pdf", filename=f"{b.baslik}.pdf")


@require_GET
@never_cache
def belge_indir(istek, kimlik):
    b = _belge(istek, kimlik)
    if not istek.user.indirme_izni:
        iz.yaz(istek, "INDIRME_RED", b.pk)
        raise PermissionDenied
    iz.yaz(istek, "INDIRME", b.pk, dosya=b.dosya.no)
    return FileResponse(b.asil.open("rb"), as_attachment=True,
                        filename=b.baslik + Path(b.asil.name).suffix)


def kapak(istek):
    _yukleyebilir(istek)
    form = KapakForm(istek.POST if istek.method == "POST" else None, kullanici=istek.user)
    if istek.method == "POST" and form.is_valid():
        k = Kapak.objects.create(dosya=form.cleaned_data["dosya_no"], tur=form.cleaned_data["tur"],
                                 olusturan=istek.user)
        iz.yaz(istek, "KAPAK", k.pk, dosya=k.dosya.no)
        return HttpResponse(kapaklar.kapak_pdf(k), content_type="application/pdf")
    return render(istek, "arsiv/kapak.html", {"form": form})


@require_GET
def ayrac(istek):
    _yukleyebilir(istek)
    return HttpResponse(kapaklar.ayrac_pdf(), content_type="application/pdf")


@require_GET
def dosya_ara(istek):
    q = istek.GET.get("q", "").strip()
    liste = Dosya.objects.gorunur(istek.user).select_related("musteri").filter(
        Q(no__icontains=q) | Q(musteri__ad__icontains=q) | Q(esas_no__icontains=q))[:15] if q else []
    return JsonResponse({"dosyalar": [{"no": d.no, "ad": str(d)} for d in liste]})


def _mudur(istek):
    if istek.user.rol != Rol.ORTAK:
        raise PermissionDenied


def musteri_aktar(istek):
    _mudur(istek)
    if istek.method == "POST" and (f := istek.FILES.get("dosya")):
        try:
            if f.size > aktar.DOSYA_SINIRI:
                raise aktar.AktarimHatasi(f"Dosya en çok {aktar.DOSYA_SINIRI // 1024 ** 2} MB olabilir.")
            veri = f.read()
            satirlar = aktar.oku(veri)
        except aktar.AktarimHatasi as h:
            messages.error(istek, str(h))
        else:
            MusteriAktarim.objects.filter(
                Q(yukleyen=istek.user) | Q(zaman__lt=timezone.now() - timedelta(days=1))).delete()
            a = MusteriAktarim.objects.create(yukleyen=istek.user, ad=Path(f.name).name[-255:], satirlar=satirlar,
                                              sha256=hashlib.sha256(veri).hexdigest())
            return redirect("musteri_aktar_onay", a.pk)
    return render(istek, "arsiv/musteri_aktar.html", {
        "sinir_mb": aktar.DOSYA_SINIRI // 1024 ** 2, "satir_siniri": f"{aktar.SATIR_SINIRI:,}".replace(",", ".")})


def musteri_aktar_onay(istek, kimlik):
    _mudur(istek)
    if istek.method != "POST":
        a = get_object_or_404(MusteriAktarim, pk=kimlik, yukleyen=istek.user)
        return render(istek, "arsiv/musteri_aktar_onay.html", {
            "a": a, "s": aktar.karsilastir(a.satirlar, istek.user), "satir": len(a.satirlar)})
    if "vazgec" in istek.POST:
        MusteriAktarim.objects.filter(pk=kimlik, yukleyen=istek.user).delete()
        messages.info(istek, "Aktarma iptal edildi. Hiçbir kayıt değişmedi.")
        return redirect("musteri_aktar")
    try:
        with transaction.atomic():
            # Kilit, çift tıklamada listenin iki kez işlenmesini önler.
            a = get_object_or_404(MusteriAktarim.objects.select_for_update(), pk=kimlik, yukleyen=istek.user)
            sonuc = aktar.uygula(a.satirlar, istek.user, ili_degistir="ili_degistir" in istek.POST)
            iz.yaz(istek, "MUSTERI_AKTARMA", a.pk, ad=a.ad, sha256=a.sha256, **sonuc)
            a.delete()
    except IntegrityError:  # bu sırada aynı müşteri elle eklenmiş
        messages.error(istek, "Aktarma sırasında müşteri listesi değişti. Yeni durumu kontrol edip yeniden onaylayın.")
        return redirect("musteri_aktar_onay", kimlik)
    messages.success(istek, f"Aktarma tamamlandı: {sonuc['yeni']} yeni müşteri, "
                            f"{sonuc['il_eklenen'] + sonuc['il_degisen']} il güncellemesi.")
    return redirect("genel")


@require_GET
def musteri_sablon(istek):
    _mudur(istek)
    return HttpResponse(aktar.sablon(), headers={
        "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "Content-Disposition": 'attachment; filename="musteri-sablonu.xlsx"'})


@require_GET
def denetim(istek):
    if istek.user.rol != Rol.DENETCI:
        raise PermissionDenied
    kayitlar = Denetim.objects.order_by("-id")
    kisi, eylem, nesne = (istek.GET.get(a, "").strip() for a in ("kullanici", "eylem", "nesne"))
    if kisi:
        kayitlar = kayitlar.filter(kullanici=kisi)
    if eylem:
        kayitlar = kayitlar.filter(eylem=eylem)
    if nesne:
        kayitlar = kayitlar.filter(nesne=nesne)
    parametre = istek.GET.copy()
    parametre.pop("sayfa", None)
    return render(istek, "arsiv/denetim.html", {
        "sayfa": Paginator(kayitlar, 50).get_page(istek.GET.get("sayfa")), "kisi": kisi, "eylem": eylem,
        "nesne": nesne, "parametre": parametre.urlencode()})


@require_GET
def saglik(istek):
    with connection.cursor() as c:
        c.execute("SELECT 1")
    return HttpResponse("tamam", content_type="text/plain")


@require_GET
def saglik_isci(istek):
    # En uzun OCR 30 dakika sürebilir; o sırada nabız güncellenmez.
    canli = IsciNabzi.objects.filter(zaman__gte=timezone.now() - timedelta(minutes=45)).exists()
    return HttpResponse("tamam" if canli else "isci yok", status=200 if canli else 503,
                        content_type="text/plain")
