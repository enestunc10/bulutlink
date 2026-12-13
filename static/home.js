const REFRESH_MS = 3000;

const PLACES = {
  IaaS: {
    sign: "sign-iaas",
    badge: "env-iaas",
    text: "Bu sayfa ekibin kurduğu sanal sunucuda çalışıyor. İşletim sistemi, veritabanı ve web sunucusu ekibin sorumluluğunda.",
  },
  PaaS: {
    sign: "sign-paas",
    badge: "env-paas",
    text: "Bu sayfa hazır bir platformda çalışıyor. Ekip yalnızca kodu gönderdi. Sunucuyu, veritabanını ve HTTPS'i platform yönetiyor.",
  },
  Local: {
    sign: "sign-local",
    badge: "env-local",
    text: "Bu sayfa geliştirme bilgisayarında çalışıyor.",
  },
};

const els = {
  envBadge: document.getElementById("envBadge"),
  sign: document.getElementById("sign"),
  qr: document.getElementById("exampleQr"),
  link: document.getElementById("exampleLink"),
  target: document.getElementById("exampleTarget"),
  clicks: document.getElementById("exampleClicks"),
  missing: document.getElementById("exampleMissing"),
  where: document.getElementById("whereText"),
};

let lastClicks = null;

function render(data) {
  const place = PLACES[data.deployment_mode] ?? PLACES.Local;
  els.envBadge.className = `env-tag ${place.badge}`;
  els.envBadge.textContent = `${data.deployment_mode} / ${data.cloud_provider}`;
  els.where.textContent = place.text;

  const example = data.example;
  els.sign.className = `sign ${place.sign}${example ? "" : " hidden"}`;
  els.missing.classList.toggle("hidden", Boolean(example));
  if (!example) return;

  const qrPath = `/qr/${example.short_code}.png`;
  if (els.qr.getAttribute("src") !== qrPath) els.qr.src = qrPath;
  els.link.href = example.short_url;
  els.link.textContent = `/${example.short_code}`;
  els.target.textContent = example.original_url.replace(/^https?:\/\//, "").replace(/\/$/, "");
  els.clicks.textContent = example.click_count.toLocaleString("tr-TR");

  if (lastClicks !== null && example.click_count > lastClicks) {
    els.clicks.classList.remove("sign-bump");
    void els.clicks.offsetWidth; // Animasyonu her yeni tıklamada baştan başlatır
    els.clicks.classList.add("sign-bump");
  }
  lastClicks = example.click_count;
}

async function refresh() {
  try {
    const response = await fetch("/api/welcome", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    render(await response.json());
  } catch (error) {
    console.error("Karşılama bilgisi alınamadı, son değerler korunuyor:", error);
  } finally {
    setTimeout(refresh, REFRESH_MS);
  }
}

refresh();
