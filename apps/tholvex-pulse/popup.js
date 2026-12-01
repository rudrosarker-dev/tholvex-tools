let currentSettings = null;

function formatTime(sec) {
  const m = Math.floor((sec || 0) / 60);
  if (m < 60) return `${m}m`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

function renderPopup(settings, stats) {
  currentSettings = settings;
  document.getElementById("todayTime").textContent = formatTime(stats.totalSeconds);
  document.getElementById("todayReels").textContent = String(stats.reelsTotal || 0);

  document.getElementById("tAutoScroll").checked = !!settings.autoScroll;
  document.getElementById("tAdBlocker").checked = !!settings.adBlocker;
  document.getElementById("tReelsCounter").checked = !!settings.reelsCounter;
  document.getElementById("tFocusMode").checked = !!settings.focusMode;
  document.getElementById("tWidget").checked = !!settings.showFloatingWidget;
  document.getElementById("tPauseTab").checked = !!settings.pauseOnTabSwitch;
  document.getElementById("tMaxQual").checked = settings.alwaysMaxQuality !== false;

  document.querySelectorAll(".spd-btn").forEach(btn => {
    btn.classList.toggle("active", Number(btn.dataset.spd) === Number(settings.playbackSpeed || 1));
  });
}

async function savePatch(patch) {
  currentSettings = { ...currentSettings, ...patch };
  await chrome.storage.local.set({ settings: currentSettings });
}

chrome.runtime.sendMessage({ type: "GET_STATE" }, (resp) => {
  if (resp?.ok) renderPopup(resp.settings, resp.stats);
});

document.getElementById("tAutoScroll").addEventListener("change", e => savePatch({ autoScroll: e.target.checked }));
document.getElementById("tAdBlocker").addEventListener("change", e => savePatch({ adBlocker: e.target.checked }));
document.getElementById("tReelsCounter").addEventListener("change", e => savePatch({ reelsCounter: e.target.checked }));
document.getElementById("tFocusMode").addEventListener("change", e => savePatch({ focusMode: e.target.checked }));
document.getElementById("tWidget").addEventListener("change", e => savePatch({ showFloatingWidget: e.target.checked }));
document.getElementById("tPauseTab").addEventListener("change", e => savePatch({ pauseOnTabSwitch: e.target.checked }));
document.getElementById("tMaxQual").addEventListener("change", e => savePatch({ alwaysMaxQuality: e.target.checked, preferredQuality: e.target.checked ? "max" : "auto" }));

document.querySelectorAll(".spd-btn").forEach(btn => {
  btn.addEventListener("click", async () => {
    await savePatch({ playbackSpeed: Number(btn.dataset.spd) });
    document.querySelectorAll(".spd-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
  });
});

document.getElementById("openDash").addEventListener("click", () => {
  chrome.tabs.create({ url: chrome.runtime.getURL("dashboard.html") });
});
