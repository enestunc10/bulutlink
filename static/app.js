const state = {
  links: [],
  latestCode: null,
};

const els = {
  envBadge: document.getElementById("envBadge"),
  statLinks: document.getElementById("statLinks"),
  statProvider: document.getElementById("statProvider"),
  statClicks: document.getElementById("statClicks"),
  statUptime: document.getElementById("statUptime"),
  statStorage: document.getElementById("statStorage"),
  statStorageDir: document.getElementById("statStorageDir"),
  statDb: document.getElementById("statDb"),
  statHost: document.getElementById("statHost"),
  form: document.getElementById("shortenForm"),
  submitBtn: document.getElementById("submitBtn"),
  formError: document.getElementById("formError"),
  resultBox: document.getElementById("resultBox"),
  resultQrImg: document.getElementById("resultQrImg"),
  resultQrDownload: document.getElementById("resultQrDownload"),
  resultTitle: document.getElementById("resultTitle"),
  resultShortUrl: document.getElementById("resultShortUrl"),
  resultOriginalUrl: document.getElementById("resultOriginalUrl"),
  copyResultBtn: document.getElementById("copyResultBtn"),
  openResultAnalyticsBtn: document.getElementById("openResultAnalyticsBtn"),
  searchInput: document.getElementById("searchInput"),
  refreshBtn: document.getElementById("refreshBtn"),
  linksTableBody: document.getElementById("linksTableBody"),
  curlSnippet: document.getElementById("curlSnippet"),
  copyCurlBtn: document.getElementById("copyCurlBtn"),
  modal: document.getElementById("analyticsModal"),
  modalBackdrop: document.getElementById("modalBackdrop"),
  closeModalBtn: document.getElementById("closeModalBtn"),
  modalTitle: document.getElementById("modalTitle"),
  modalSubtitle: document.getElementById("modalSubtitle"),
  anTotalClicks: document.getElementById("anTotalClicks"),
  anUniqueVisitors: document.getElementById("anUniqueVisitors"),
  anCreatedAt: document.getElementById("anCreatedAt"),
  anQrImg: document.getElementById("anQrImg"),
  anQrDownload: document.getElementById("anQrDownload"),
  dailyChart: document.getElementById("dailyChart"),
  deviceList: document.getElementById("deviceList"),
  recentClicksBody: document.getElementById("recentClicksBody"),
  toast: document.getElementById("toast"),
};

let toastTimer = null;

function showToast(message) {
  els.toast.textContent = message;
  els.toast.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => els.toast.classList.add("hidden"), 2600);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatDate(isoString) {
  const date = new Date(isoString);
  return date.toLocaleString("tr-TR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatUptime(seconds) {
  if (seconds < 60) return `${seconds} sn`;
  const mins = Math.floor(seconds / 60);
  if (mins < 60) return `${mins} dk`;
  const hours = Math.floor(mins / 60);
  const remMins = mins % 60;
  return `${hours} sa ${remMins} dk`;
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    showToast("Panoya kopyalandı!");
  } catch {
    showToast("Kopyalama başarısız oldu.");
  }
}

function updateCurlSnippet() {
  const origin = window.location.origin;
  els.curlSnippet.textContent = `curl -u bulutlink -X POST "${origin}/api/links" \\
  -H "Content-Type: application/json" \\
  -d '{"original_url": "https://www.ankara.edu.tr", "title": "Ankara Üniversitesi"}'`;
}

async function fetchHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();

    const mode = (data.deployment_mode || "Local").toLowerCase();
    els.envBadge.className = "env-tag";
    if (mode.includes("iaas")) {
      els.envBadge.classList.add("env-iaas");
    } else if (mode.includes("paas")) {
      els.envBadge.classList.add("env-paas");
    } else {
      els.envBadge.classList.add("env-local");
    }
    els.envBadge.textContent = `${data.deployment_mode} / ${data.cloud_provider}`;

    els.statLinks.textContent = data.total_links;
    els.statProvider.textContent = data.instance_spec || data.cloud_provider;
    els.statClicks.textContent = data.total_clicks;
    els.statUptime.textContent = `Çalışma süresi: ${formatUptime(data.uptime_seconds)}`;
    els.statStorage.textContent = `${data.qr_files_count} PNG (${data.storage_used_kb} KB)`;
    els.statStorageDir.textContent = data.storage_dir;
    els.statStorageDir.title = data.storage_dir;
    els.statDb.textContent = data.database_engine;
    els.statHost.textContent = `${data.hostname} (Python ${data.python_version})`;
  } catch (err) {
    console.error("Health yüklenemedi:", err);
  }
}

async function fetchLinks(query = "") {
  try {
    const url = query ? `/api/links?q=${encodeURIComponent(query)}` : "/api/links";
    const res = await fetch(url);
    state.links = await res.json();
    renderLinksTable();
  } catch (err) {
    console.error("Linkler yüklenemedi:", err);
  }
}

function renderLinksTable() {
  if (!state.links.length) {
    els.linksTableBody.innerHTML =
      '<tr><td colspan="5" class="empty-cell">Henüz oluşturulmuş kısa link yok. Yukarıdan ilk linkinizi oluşturun.</td></tr>';
    return;
  }

  els.linksTableBody.innerHTML = state.links
    .map((item) => {
      const titleHtml = item.title
        ? `<span class="target-title">${escapeHtml(item.title)}</span>`
        : "";
      return `
        <tr>
          <td>
            <a class="code-link" href="${escapeHtml(item.short_url)}" target="_blank" rel="noopener">/${escapeHtml(item.short_code)}</a>
            <div class="date-sub">${formatDate(item.created_at)}</div>
          </td>
          <td>
            ${titleHtml}
            <span class="target-url" title="${escapeHtml(item.original_url)}">${escapeHtml(item.original_url)}</span>
          </td>
          <td class="num"><span class="click-num">${item.click_count}</span></td>
          <td>
            <img
              src="${escapeHtml(item.qr_url)}"
              alt="QR"
              class="qr-thumb"
              title="Analitik ve QR"
              data-analytics="${escapeHtml(item.short_code)}"
            />
          </td>
          <td>
            <div class="row-actions">
              <button type="button" class="btn btn-outline btn-sm" data-copy="${escapeHtml(item.short_url)}">Kopyala</button>
              <button type="button" class="btn btn-outline btn-sm" data-analytics="${escapeHtml(item.short_code)}">Analitik</button>
              <button type="button" class="btn btn-danger btn-sm" data-delete="${escapeHtml(item.short_code)}">Sil</button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");
}

async function handleCreateLink(e) {
  e.preventDefault();
  els.formError.classList.add("hidden");
  els.submitBtn.disabled = true;
  els.submitBtn.textContent = "Oluşturuluyor...";

  const payload = {
    original_url: document.getElementById("originalUrl").value.trim(),
    custom_alias: document.getElementById("customAlias").value.trim() || null,
    title: document.getElementById("linkTitle").value.trim() || null,
  };

  try {
    const res = await fetch("/api/links", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Kısa link oluşturulamadı.");
    }

    state.latestCode = data.short_code;
    els.resultTitle.textContent = data.title || `/${data.short_code}`;
    els.resultShortUrl.href = data.short_url;
    els.resultShortUrl.textContent = data.short_url;
    els.resultOriginalUrl.textContent = data.original_url;
    els.resultQrImg.src = `${data.qr_url}?t=${Date.now()}`;
    els.resultQrDownload.href = `${data.qr_url}?download=1`;
    els.resultBox.classList.remove("hidden");

    els.form.reset();
    showToast("Kısa link ve QR kod oluşturuldu!");
    await Promise.all([fetchHealth(), fetchLinks(els.searchInput.value.trim())]);
  } catch (err) {
    els.formError.textContent = err.message;
    els.formError.classList.remove("hidden");
  } finally {
    els.submitBtn.disabled = false;
    els.submitBtn.textContent = "Kısalt";
  }
}

async function openAnalytics(shortCode) {
  try {
    const res = await fetch(`/api/links/${encodeURIComponent(shortCode)}`);
    if (!res.ok) {
      showToast("Analitik verisi alınamadı.");
      return;
    }
    const data = await res.json();

    els.modalTitle.textContent = data.link.title || `/${data.link.short_code} Analitiği`;
    els.modalSubtitle.textContent = `${data.link.short_url}  →  ${data.link.original_url}`;
    els.anTotalClicks.textContent = data.total_clicks;
    els.anUniqueVisitors.textContent = data.unique_visitors;
    els.anCreatedAt.textContent = formatDate(data.link.created_at);
    els.anQrImg.src = data.link.qr_url;
    els.anQrDownload.href = `${data.link.qr_url}?download=1`;

    // Son 7 gün grafiği
    const maxClicks = Math.max(1, ...data.daily_clicks.map((d) => d.clicks));
    els.dailyChart.innerHTML = data.daily_clicks
      .map((d) => {
        const pct = Math.max(6, Math.round((d.clicks / maxClicks) * 100));
        const label = d.date.slice(5); // MM-DD
        return `
          <div class="bar-col">
            <span class="bar-val">${d.clicks}</span>
            <div class="bar-fill" style="height:${d.clicks === 0 ? 4 : pct}%"></div>
            <span class="bar-date">${label}</span>
          </div>
        `;
      })
      .join("");

    // Cihaz dağılımı
    if (!data.device_breakdown.length) {
      els.deviceList.innerHTML = '<p class="muted">Henüz cihaz verisi yok.</p>';
    } else {
      const total = Math.max(1, data.total_clicks);
      els.deviceList.innerHTML = data.device_breakdown
        .map((row) => {
          const pct = Math.round((row.count / total) * 100);
          return `
            <div class="device-row">
              <div class="device-row-top">
                <span>${escapeHtml(row.device)}</span>
                <strong>${row.count} (%${pct})</strong>
              </div>
              <div class="device-track">
                <div class="device-bar" style="width:${pct}%"></div>
              </div>
            </div>
          `;
        })
        .join("");
    }

    // Son tıklamalar
    if (!data.recent_clicks.length) {
      els.recentClicksBody.innerHTML =
        '<tr><td colspan="4" class="empty-cell">Bu linke henüz tıklanmadı. Kısa linki açarak test edebilirsiniz.</td></tr>';
    } else {
      els.recentClicksBody.innerHTML = data.recent_clicks
        .map(
          (c) => `
          <tr>
            <td>${formatDate(c.clicked_at)}</td>
            <td>${escapeHtml(c.device_type)}</td>
            <td class="mono">${escapeHtml(c.ip_address || "—")}</td>
            <td class="muted">${escapeHtml(c.referer || "Doğrudan")}</td>
          </tr>
        `
        )
        .join("");
    }

    els.modal.classList.remove("hidden");
  } catch (err) {
    console.error(err);
    showToast("Analitik yüklenirken hata oluştu.");
  }
}

async function deleteLink(shortCode) {
  if (!confirm(`/${shortCode} kısa linki ve QR dosyası silinsin mi?`)) return;
  try {
    const res = await fetch(`/api/links/${encodeURIComponent(shortCode)}`, {
      method: "DELETE",
    });
    if (!res.ok) throw new Error("Silme başarısız.");
    showToast(`/${shortCode} silindi.`);
    await Promise.all([fetchHealth(), fetchLinks(els.searchInput.value.trim())]);
  } catch {
    showToast("Link silinemedi.");
  }
}

function closeModal() {
  els.modal.classList.add("hidden");
}

// Event Listeners
els.form.addEventListener("submit", handleCreateLink);
els.copyResultBtn.addEventListener("click", () => copyText(els.resultShortUrl.textContent));
els.openResultAnalyticsBtn.addEventListener("click", () => {
  if (state.latestCode) openAnalytics(state.latestCode);
});
els.copyCurlBtn.addEventListener("click", () => copyText(els.curlSnippet.textContent));

els.refreshBtn.addEventListener("click", () => {
  fetchHealth();
  fetchLinks(els.searchInput.value.trim());
});

let searchTimer = null;
els.searchInput.addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => fetchLinks(e.target.value.trim()), 250);
});

els.linksTableBody.addEventListener("click", (e) => {
  const copyTarget = e.target.closest("[data-copy]");
  if (copyTarget) {
    copyText(copyTarget.getAttribute("data-copy"));
    return;
  }
  const analyticsTarget = e.target.closest("[data-analytics]");
  if (analyticsTarget) {
    openAnalytics(analyticsTarget.getAttribute("data-analytics"));
    return;
  }
  const deleteTarget = e.target.closest("[data-delete]");
  if (deleteTarget) {
    deleteLink(deleteTarget.getAttribute("data-delete"));
  }
});

els.closeModalBtn.addEventListener("click", closeModal);
els.modalBackdrop.addEventListener("click", closeModal);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeModal();
});

// İlk yükleme
updateCurlSnippet();
fetchHealth();
fetchLinks();
