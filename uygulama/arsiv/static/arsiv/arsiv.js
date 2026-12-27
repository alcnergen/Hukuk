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
