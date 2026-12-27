from django.contrib.auth.views import LogoutView
from django.urls import include, path
from two_factor.views import (BackupTokensView, LoginView, QRGeneratorView,
                              SetupCompleteView, SetupView)

from portal import views as v

iki_faktor = ([
    path("giris/", LoginView.as_view(), name="login"),
    path("2fa/kur/", SetupView.as_view(), name="setup"),
    path("2fa/qr/", QRGeneratorView.as_view(), name="qr"),
    path("2fa/tamam/", SetupCompleteView.as_view(), name="setup_complete"),
    path("2fa/yedek-kodlar/", BackupTokensView.as_view(), name="backup_tokens"),
], "two_factor")

urlpatterns = [
    path("", v.genel, name="genel"),
    path("belge/<uuid:kimlik>/", v.belge, name="belge"),
    path("belge/<uuid:kimlik>/indir/", v.belge_indir, name="belge_indir"),
    path("davet/<str:anahtar>/", v.davet, name="davet"),
    path("aktarim/durum/", v.aktarim_durum, name="aktarim_durum"),
    path("aktarim/belge/<uuid:kimlik>/", v.aktarim_belge, name="aktarim_belge"),
    path("aktarim/kayitlar/", v.aktarim_kayitlar, name="aktarim_kayitlar"),
    path("saglik/", v.saglik, name="saglik"),
    path("cikis/", LogoutView.as_view(), name="cikis"),
    path("", include(iki_faktor)),
]
