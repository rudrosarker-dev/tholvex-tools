let settings = null;
let historyDays = [];

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.style.display = "block";
  setTimeout(() => { el.style.display = "none"; }, 2200);
}

function formatDuration(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m`;
  return `${sec}s`;
}

function getAggregatedStats(range) {
  if (range === "today" || !historyDays.length) {
    return historyDays[0] || { totalSeconds: 0, domains: {}, reelsTotal: 0, reelsByPlatform: {}, adsBlocked: 0 };
  }
  const agg = {
    totalSeconds: 0,
    domains: {},
    reelsTotal: 0,
    reelsByPlatform: { youtube: 0, facebook: 0, instagram: 0, tiktok: 0 },
    adsBlocked: 0
  };
  for (const d of historyDays) {
    agg.totalSeconds += d.totalSeconds || 0;
    agg.reelsTotal += d.reelsTotal || 0;
    agg.adsBlocked += d.adsBlocked || 0;
    for (const [dom, s] of Object.entries(d.domains || {})) {
      agg.domains[dom] = (agg.domains[dom] || 0) + s;
    }
    for (const [p, c] of Object.entries(d.reelsByPlatform || {})) {
      agg.reelsByPlatform[p] = (agg.reelsByPlatform[p] || 0) + c;
    }
  }
  return agg;
}

function colorForDomain(dom) {
  if (dom.includes("youtube")) return "#E84A2D";
  if (dom.includes("facebook")) return "#2D30DA";
  if (dom.includes("instagram")) return "#F4AE3F";
  if (dom.includes("tiktok")) return "#1EA866";
  return "#5B6478";
}

function renderDashboard() {
  const range = document.getElementById("rangeSelect").value;
  const st = getAggregatedStats(range);

  document.getElementById("kpiTime").textContent = formatDuration(st.totalSeconds);
  document.getElementById("kpiReels").textContent = String(st.reelsTotal || 0);
  document.getElementById("kpiAds").textContent = String(st.adsBlocked || 0);

  const sortedDomains = Object.entries(st.domains || {}).sort((a, b) => b[1] - a[1]);
  document.getElementById("kpiTop").textContent = sortedDomains.length ? sortedDomains[0][0] : "None";

  const sitesEl = document.getElementById("sitesList");
  if (!sortedDomains.length) {
    sitesEl.innerHTML = `<p style="color:#6E6A62;font-size:14px;">No browsing data yet. Browse any website to start tracking automatically.</p>`;
  } else {
    const maxSec = Math.max(sortedDomains[0][1], 1);
    sitesEl.innerHTML = sortedDomains.slice(0, 8).map(([dom, sec]) => {
      const pct = Math.max(4, Math.round((sec / maxSec) * 100));
      return `
        <div class="site-row">
          <div class="site-top"><span>${dom}</span><span>${formatDuration(sec)}</span></div>
          <div class="bar-bg"><div class="bar-fill" style="width:${pct}%;background:${colorForDomain(dom)};"></div></div>
        </div>
      `;
    }).join("");
  }

  const rb = st.reelsByPlatform || {};
  document.getElementById("reelsBreakdown").innerHTML = [
    ["YouTube Shorts", rb.youtube || 0],
    ["Facebook Reels", rb.facebook || 0],
    ["Instagram Reels", rb.instagram || 0],
    ["TikTok Videos", rb.tiktok || 0]
  ].map(([label, val]) => `<div class="r-chip"><span>${label}</span><span>${val}</span></div>`).join("");

  if (settings) {
    const fb = document.getElementById("focusBtn");
    fb.textContent = settings.focusMode ? "FOCUS MODE: ON" : "FOCUS MODE: OFF";
    fb.className = `pill-btn ${settings.focusMode ? "pill-green" : "pill-red"}`;

    document.getElementById("pYoutube").checked = !!settings.platforms.youtube;
    document.getElementById("pFacebook").checked = !!settings.platforms.facebook;
    document.getElementById("pInstagram").checked = !!settings.platforms.instagram;
    document.getElementById("pTiktok").checked = !!settings.platforms.tiktok;
    document.getElementById("delaySel").value = String(settings.autoScrollDelaySec || 0);
    document.getElementById("pPauseTyping").checked = !!settings.pauseOnComment;
    document.getElementById("pAdBlock").checked = !!settings.adBlocker;
    document.getElementById("limitsToggle").checked = !!settings.limitsEnabled;

    const limitsEl = document.getElementById("limitsList");
    limitsEl.innerHTML = Object.entries(settings.siteLimits || {}).map(([dom, mins]) => `
      <div class="limit-row">
        <span>${dom}</span>
        <div style="display:flex;align-items:center;gap:8px;">
          <span style="background:#EDE7D6;padding:4px 10px;border-radius:999px;font-size:12px;">${mins}m / day</span>
          <button data-del="${dom}" style="border:none;background:#FDDAD2;color:#E84A2D;border-radius:999px;padding:4px 9px;font-weight:800;cursor:pointer;">✕</button>
        </div>
      </div>
    `).join("");

    limitsEl.querySelectorAll("button[data-del]").forEach(btn => {
      btn.addEventListener("click", async () => {
        delete settings.siteLimits[btn.dataset.del];
        await saveSettings();
        renderDashboard();
      });
    });
  }
}

async function saveSettings() {
  await chrome.storage.local.set({ settings });
  toast("Saved!");
}

async function loadAll() {
  chrome.runtime.sendMessage({ type: "GET_STATE" }, (sResp) => {
    if (sResp?.ok) settings = sResp.settings;
    chrome.runtime.sendMessage({ type: "GET_HISTORY" }, (hResp) => {
      if (hResp?.ok) historyDays = hResp.days || [];
      renderDashboard();
    });
  });
}

document.getElementById("rangeSelect").addEventListener("change", renderDashboard);

document.getElementById("focusBtn").addEventListener("click", async () => {
  settings.focusMode = !settings.focusMode;
  await saveSettings();
  renderDashboard();
});

["pYoutube", "pFacebook", "pInstagram", "pTiktok"].forEach(id => {
  const key = id.slice(1).toLowerCase();
  document.getElementById(id).addEventListener("change", async (e) => {
    settings.platforms[key] = e.target.checked;
    await saveSettings();
  });
});

document.getElementById("delaySel").addEventListener("change", async (e) => {
  settings.autoScrollDelaySec = Number(e.target.value);
  await saveSettings();
});
document.getElementById("pPauseTyping").addEventListener("change", async (e) => {
  settings.pauseOnComment = e.target.checked;
  await saveSettings();
});
document.getElementById("pAdBlock").addEventListener("change", async (e) => {
  settings.adBlocker = e.target.checked;
  await saveSettings();
});
document.getElementById("limitsToggle").addEventListener("change", async (e) => {
  settings.limitsEnabled = e.target.checked;
  await saveSettings();
});

document.getElementById("addLimitBtn").addEventListener("click", async () => {
  const dom = document.getElementById("newLimitDomain").value.trim().replace(/^https?:\/\//, "").replace(/^www\./, "").split("/")[0].toLowerCase();
  const mins = parseInt(document.getElementById("newLimitMins").value, 10);
  if (!dom || !mins || mins < 1) return toast("Enter valid domain & minutes");
  settings.siteLimits[dom] = mins;
  document.getElementById("newLimitDomain").value = "";
  document.getElementById("newLimitMins").value = "";
  await saveSettings();
  renderDashboard();
});

document.getElementById("exportBtn").addEventListener("click", () => {
  const blob = new Blob([JSON.stringify({ exportedAt: new Date().toISOString(), historyDays, settings }, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "tholvex_pulse_report.json";
  a.click();
});

document.getElementById("resetBtn").addEventListener("click", () => {
  if (!confirm("Reset today's screen time, reels count, and ads count?")) return;
  chrome.runtime.sendMessage({ type: "RESET_TODAY" }, () => {
    toast("Today's stats reset!");
    loadAll();
  });
});

loadAll();
setInterval(loadAll, 10000);
