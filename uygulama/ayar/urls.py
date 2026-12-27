from django.contrib.auth.views import LogoutView
from django.urls import include, path
from two_factor.views import (BackupTokensView, LoginView, QRGeneratorView,
                              SetupCompleteView, SetupView)

from arsiv import views as v
from arsiv.admin import site

# Paketin "2FA kapat" ekranı bilerek eklenmedi.
iki_faktor = ([
    path("giris/", LoginView.as_view(), name="login"),
    path("2fa/kur/", SetupView.as_view(), name="setup"),
    path("2fa/qr/", QRGeneratorView.as_view(), name="qr"),
    path("2fa/tamam/", SetupCompleteView.as_view(), name="setup_complete"),
    path("2fa/yedek-kodlar/", BackupTokensView.as_view(), name="backup_tokens"),
], "two_factor")

urlpatterns = [
    path("", v.genel, name="genel"),
    path("ara/", v.arama, name="arama"),
    path("yukle/", v.yukle, name="yukle"),
    path("yuklemeler/", v.yuklemeler, name="yuklemeler"),
    path("kontrol/", v.kontrol, name="kontrol"),
    path("belge/<uuid:kimlik>/", v.belge, name="belge"),
    path("belge/<uuid:kimlik>/pdf/", v.belge_pdf, name="belge_pdf"),
    path("belge/<uuid:kimlik>/indir/", v.belge_indir, name="belge_indir"),
    path("kapak/", v.kapak, name="kapak"),
    path("kapak/ayrac/", v.ayrac, name="ayrac"),
    path("dosya-ara/", v.dosya_ara, name="dosya_ara"),
    path("musteriler/", v.musteriler, name="musteriler"),
    path("musteri/<int:kimlik>/", v.musteri, name="musteri"),
    path("musteri/<int:kimlik>/akis/", v.akis_baslat, name="akis_baslat"),
    path("musteri/<int:kimlik>/portal/", v.musteri_portal, name="musteri_portal"),
    path("musteri/<int:kimlik>/portal/onizleme/", v.portal_onizleme, name="portal_onizleme"),
    path("akis/<int:kimlik>/", v.akis_islem, name="akis_islem"),
    path("musteri-aktar/", v.musteri_aktar, name="musteri_aktar"),
    path("musteri-aktar/sablon/", v.musteri_sablon, name="musteri_sablon"),
    path("musteri-aktar/<uuid:kimlik>/", v.musteri_aktar_onay, name="musteri_aktar_onay"),
    path("denetim/", v.denetim, name="denetim"),
    path("saglik/", v.saglik, name="saglik"),
    path("saglik/isci/", v.saglik_isci, name="saglik_isci"),
    path("cikis/", LogoutView.as_view(), name="cikis"),
    path("yonetim/", site.urls),
    path("", include(iki_faktor)),
]
