from django import forms
from django.utils import timezone

from .iller import BOLGELER, IL_SECENEK
from .models import AkisSablonu, Belge, BelgeTuru, Dosya, Musteri, PortalHesabi


class TarihKutusu(forms.DateInput):
    input_type = "date"

    def __init__(self, **k):
        super().__init__(format="%Y-%m-%d", **k)


class DosyaNoAlani(forms.CharField):
    """Yalnızca kullanıcının görebildiği dosyayı kabul eder."""
    def __init__(self, **k):
        k.setdefault("widget", forms.TextInput(attrs={
            "list": "dosyalar", "autocomplete": "off", "data-dosya-ara": "",
            "placeholder": "Dosya no veya müşteri yazın"}))
        super().__init__(label=k.pop("label", "Dosya"), **k)


class DosyaliForm:
    def __init__(self, *a, kullanici, **k):
        self.kullanici = kullanici
        super().__init__(*a, **k)

    def clean_dosya_no(self):
        no = self.cleaned_data["dosya_no"].strip()
        if not no:
            return None
        d = Dosya.objects.gorunur(self.kullanici).filter(no__iexact=no).first()
        if d is None:
            raise forms.ValidationError("Bu numarayla erişebildiğiniz bir dosya yok.")
        return d


class CokluDosya(forms.ClearableFileInput):
    allow_multiple_selected = True


class YuklemeForm(DosyaliForm, forms.Form):
    dosya_no = DosyaNoAlani(required=False, help_text="Kapak sayfasıyla taradıysanız boş bırakın.")
    tur = forms.ModelChoiceField(BelgeTuru.objects, required=False, label="Belge türü",
                                 empty_label="Sistem önersin")
    tarih = forms.DateField(required=False, label="Belge tarihi", widget=TarihKutusu())


class TutanakForm(forms.Form):
    tur = forms.ModelChoiceField(BelgeTuru.objects.filter(tutanak=True), label="Tutanak türü", empty_label=None)
    tarih = forms.DateField(label="Tutanak tarihi", widget=TarihKutusu())
    dosya = forms.ModelChoiceField(Dosya.objects.none(), required=False, label="İlgili dosya",
                                   empty_label="Müşteri geneli (dosyaya bağlı değil)")
    baslik = forms.CharField(required=False, max_length=200, label="Başlık",
                             help_text="Boş bırakılırsa dosyanın adı kullanılır.")

    def __init__(self, *a, dosyalar, **k):
        super().__init__(*a, **k)
        self.fields["dosya"].queryset = dosyalar.filter(genel=False)
        self.fields["dosya"].label_from_instance = lambda d: f"{d.no} {d.konu}".strip()

    def clean_tarih(self):
        t = self.cleaned_data["tarih"]
        if t > timezone.localdate():
            raise forms.ValidationError("Tutanak tarihi gelecekte olamaz.")
        return t


class AkisForm(forms.Form):
    sablon = forms.ModelChoiceField(AkisSablonu.objects.filter(adimlar__isnull=False).distinct(), label="Akış")
    akis_dosya = forms.ModelChoiceField(Dosya.objects.none(), required=False, label="İlgili dosya",
                                        empty_label="Müşteri geneli")

    def __init__(self, *a, dosyalar, **k):
        super().__init__(*a, **k)
        self.fields["akis_dosya"].queryset = dosyalar.filter(genel=False)
        self.fields["akis_dosya"].label_from_instance = lambda d: f"{d.no} {d.konu}".strip()


class PortalHesapForm(forms.ModelForm):
    class Meta:
        model = PortalHesabi
        fields = ["ad", "eposta"]

    def clean_eposta(self):
        e = self.cleaned_data["eposta"].strip().lower()
        if PortalHesabi.objects.filter(eposta=e).exists():
            raise forms.ValidationError("Bu e-posta adresiyle bir hesap zaten var.")
        return e


class KapakForm(DosyaliForm, forms.Form):
    dosya_no = DosyaNoAlani()
    tur = forms.ModelChoiceField(BelgeTuru.objects, required=False, label="Belge türü",
                                 empty_label="Karışık / belirsiz")


class BelgeForm(DosyaliForm, forms.ModelForm):
    dosya_no = DosyaNoAlani()
    field_order = ["dosya_no", "tur", "tarih", "baslik"]

    class Meta:
        model = Belge
        fields = ["tur", "tarih", "baslik"]
        widgets = {"tarih": TarihKutusu()}

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.fields["tur"].required = True
        self.initial["dosya_no"] = self.instance.dosya.no
        self.onerilen = []
        for alan in ("tur", "tarih"):
            if not self.initial.get(alan) and self.instance.oneri.get(alan):
                self.initial[alan] = self.instance.oneri[alan]
                self.onerilen.append(alan)

    def save(self, commit=True):
        self.instance.dosya = self.cleaned_data["dosya_no"]
        self.instance.onayli = True
        self.instance.save(update_fields=["dosya", "tur", "tarih", "baslik", "onayli"])
        return self.instance


class AramaForm(forms.Form):
    q = forms.CharField(required=False, max_length=300)
    yil = forms.IntegerField(required=False, min_value=1900, max_value=2100, label="Yıl")
    tur = forms.ModelChoiceField(BelgeTuru.objects, required=False, label="Belge türü", empty_label="Hepsi")
    musteri = forms.ModelChoiceField(Musteri.objects.none(), required=False, label="Müşteri",
                                      empty_label="Hepsi")
    bolge = forms.ChoiceField(required=False, label="Bölge", choices=[("", "Hepsi"), *BOLGELER.items()])
    il = forms.TypedChoiceField(required=False, label="İl", coerce=int, empty_value=None,
                                choices=[("", "Hepsi"), *IL_SECENEK])
    dosya_no = DosyaNoAlani(required=False, label="Dosya no")
    esas_no = forms.CharField(required=False, label="Esas no")
    ilk = forms.DateField(required=False, label="Başlangıç", widget=TarihKutusu())
    son = forms.DateField(required=False, label="Bitiş", widget=TarihKutusu())

    def __init__(self, *a, kullanici, **k):
        super().__init__(*a, **k)
        for alan in self.fields.values():  # filtreler arama kutusunun formu dışında durur
            alan.widget.attrs["form"] = "arama"
        # Göremediği müşterinin adı listede de çıkmaz.
        belgeler = Belge.objects.gorunur(kullanici)
        self.fields["musteri"].queryset = Musteri.objects.filter(dosya__in=belgeler.values("dosya")).distinct()
