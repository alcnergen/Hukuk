"use strict";
// Dosya no kutusu: yazdıkça yalnızca erişilebilen dosyaları önerir.
const liste = document.getElementById("dosyalar");
let bekleyen;
document.querySelectorAll("[data-dosya-ara]").forEach((kutu) => {
  kutu.addEventListener("input", () => {
    clearTimeout(bekleyen);
    bekleyen = setTimeout(async () => {
      const yanit = await fetch(`${liste.dataset.adres}?q=${encodeURIComponent(kutu.value)}`);
      if (!yanit.ok || yanit.redirected) return;
      const { dosyalar } = await yanit.json();
      liste.replaceChildren(...dosyalar.map((d) => {
        const o = document.createElement("option");
        o.value = d.no;
        o.label = d.ad;
        return o;
      }));
    }, 200);
  });
});

// Arama sonucu: geniş ekranda yan bölmede açılır, dar ekranda belge sayfasına gider.
const bolme = document.getElementById("onizleme");
if (bolme) {
  document.querySelectorAll("[data-onizle]").forEach((a) => {
    a.addEventListener("click", (olay) => {
      if (olay.ctrlKey || olay.metaKey || olay.shiftKey || innerWidth <= 1100) return;
      olay.preventDefault();
      document.querySelector(".sonuc.secili")?.classList.remove("secili");
      a.closest(".sonuc").classList.add("secili");
      const cerceve = document.createElement("iframe");
      cerceve.title = `Önizleme: ${a.textContent}`;
      cerceve.src = a.dataset.onizle;
      bolme.replaceChildren(cerceve);
      a.insertAdjacentElement("afterend", document.getElementById("ayrinti") ?? Object.assign(
        document.createElement("a"), { id: "ayrinti", className: "rozet", textContent: "Belge sayfası" }));
      document.getElementById("ayrinti").href = a.href;
    });
  });
}

const birak = document.getElementById("birak");
if (birak) {
  const girdi = birak.querySelector("input[type=file]");
  const yaz = () => {
    const f = [...girdi.files];
    document.getElementById("secilen").textContent =
      f.length ? `${f.length} dosya seçildi: ${f.slice(0, 3).map((x) => x.name).join(", ")}${f.length > 3 ? "…" : ""}` : "";
  };
  girdi.addEventListener("change", yaz);
  ["dragover", "dragleave", "drop"].forEach((ad) => birak.addEventListener(ad, (olay) => {
    olay.preventDefault();
    birak.classList.toggle("ustunde", ad === "dragover");
    if (ad === "drop") { girdi.files = olay.dataTransfer.files; yaz(); }
  }));
}

// Dar ekranda sonuçlar filtrelerin altında kaybolmasın.
if (innerWidth <= 1100) document.querySelector(".uclu details")?.removeAttribute("open");

// Harita: il/bölge görünümü, ipucu ve bölge vurgusu. Betik çalışmasa da il bağlantıları ve tablo kullanılabilir.
const harita = document.getElementById("harita");
if (harita) {
  const ipucu = document.getElementById("ipucu");
  const yollar = [...harita.querySelectorAll(".il")];
  const vurgula = (bolge) => yollar.forEach((y) => y.classList.toggle("vurgu", y.dataset.bolge === bolge));
  harita.querySelectorAll("button[data-mod]").forEach((d) => d.addEventListener("click", () => {
    harita.dataset.mod = d.dataset.mod;
    harita.querySelectorAll("button[data-mod]").forEach((x) => x.setAttribute("aria-pressed", x === d));
  }));
  const goster = (yol, x, y) => {
    const { ad, bolgeAd, sayi, bolgeSayi, bolge } = yol.dataset;
    const bolgeModu = harita.dataset.mod === "bolge";
    const baslik = Object.assign(document.createElement("b"), { textContent: bolgeModu ? bolgeAd : ad });
    const deger = Object.assign(document.createElement("strong"), { textContent: `${bolgeModu ? bolgeSayi : sayi} müşteri` });
    const alt = Object.assign(document.createElement("small"),
      { textContent: bolgeModu ? `${ad}: ${sayi}` : `${bolgeAd} toplamı: ${bolgeSayi}` });
    ipucu.replaceChildren(baslik, deger, alt);
    ipucu.hidden = false;
    const k = harita.getBoundingClientRect();
    ipucu.style.left = `${Math.max(4, Math.min(x - k.left + 14, k.width - ipucu.offsetWidth - 8))}px`;
    ipucu.style.top = `${Math.max(4, y - k.top - ipucu.offsetHeight - 12)}px`;
    if (bolgeModu) vurgula(bolge);
  };
  const gizle = () => { ipucu.hidden = true; vurgula(null); };
  harita.querySelector("svg").addEventListener("pointermove", (o) => {
    if (o.target.matches(".il")) goster(o.target, o.clientX, o.clientY); else gizle();
  });
  harita.querySelector("svg").addEventListener("pointerleave", gizle);
  yollar.forEach((y) => y.closest("a")?.addEventListener("focus", () => {
    const k = y.getBoundingClientRect();
    if (y.closest("a").matches(":focus-visible")) goster(y, k.left + k.width / 2, k.top);
  }));
  harita.addEventListener("focusout", gizle);
  // Bölge görünümünde tıklama bölgenin tamamını açar.
  harita.querySelector("svg").addEventListener("click", (o) => {
    if (harita.dataset.mod !== "bolge" || !o.target.matches(".il") || o.ctrlKey || o.metaKey) return;
    o.preventDefault();
    location.href = document.querySelector(`[data-bolge-vurgu="${o.target.dataset.bolge}"]`).href;
  });
  document.querySelectorAll("[data-bolge-vurgu]").forEach((c) => {
    ["pointerenter", "focus"].forEach((ad) => c.addEventListener(ad, () => vurgula(c.dataset.bolgeVurgu)));
    ["pointerleave", "blur"].forEach((ad) => c.addEventListener(ad, () => vurgula(null)));
  });
}
