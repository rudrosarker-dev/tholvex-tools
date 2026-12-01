const DEFAULT_SETTINGS = {
  autoScroll: true,
  platforms: {
    youtube: true,
    facebook: true,
    instagram: true,
    tiktok: true
  },
  autoScrollDelaySec: 0,
  pauseOnComment: true,
  pauseOnTabSwitch: false,
  adBlocker: true,
  reelsCounter: true,
  showFloatingWidget: true,
  focusMode: false,
  playbackSpeed: 1.0,
  alwaysMaxQuality: true,
  preferredQuality: "max",
  limitsEnabled: true,
  siteLimits: {
    "youtube.com": 90,
    "facebook.com": 60,
    "instagram.com": 45,
    "tiktok.com": 45
  }
};

function todayKey() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function normalizeDomain(urlStr) {
  try {
    const u = new URL(urlStr);
    if (!u.protocol.startsWith("http")) return "";
    return u.hostname.replace(/^www\./, "").toLowerCase();
  } catch (e) {
    return "";
  }
}

async function getSettings() {
  const res = await chrome.storage.local.get({ settings: DEFAULT_SETTINGS });
  return {
    ...DEFAULT_SETTINGS,
    ...res.settings,
    platforms: { ...DEFAULT_SETTINGS.platforms, ...(res.settings?.platforms || {}) },
    siteLimits: { ...DEFAULT_SETTINGS.siteLimits, ...(res.settings?.siteLimits || {}) }
  };
}

async function getDayStats(dateKey = todayKey()) {
  const key = `stats_${dateKey}`;
  const res = await chrome.storage.local.get({ [key]: null });
  return res[key] || {
    date: dateKey,
    totalSeconds: 0,
    domains: {},
    reelsTotal: 0,
    reelsByPlatform: { youtube: 0, facebook: 0, instagram: 0, tiktok: 0 },
    adsBlocked: 0,
    snoozedUntil: {}
  };
}

async function saveDayStats(stats, dateKey = todayKey()) {
  await chrome.storage.local.set({ [`stats_${dateKey}`]: stats });
}

async function syncAdblockRuleset(enabled) {
  try {
    await chrome.declarativeNetRequest.updateEnabledRulesets({
      enableRulesetIds: enabled ? ["adblock_rules"] : [],
      disableRulesetIds: enabled ? [] : ["adblock_rules"]
    });
  } catch (e) {}
}

chrome.runtime.onInstalled.addListener(async () => {
  const settings = await getSettings();
  await chrome.storage.local.set({ settings });
  await syncAdblockRuleset(settings.adBlocker);
  chrome.alarms.create("tholvex_tick", { periodInMinutes: 0.25 }); // backup wakeup
});

chrome.storage.onChanged.addListener((changes) => {
  if (changes.settings?.newValue) {
    syncAdblockRuleset(!!changes.settings.newValue.adBlocker);
  }
});

// High-resolution active screen-time ticker (runs every 5s while worker is active)
let lastTickMs = Date.now();

async function recordScreenTime() {
  const now = Date.now();
  const deltaSec = Math.min(Math.max(Math.round((now - lastTickMs) / 1000), 1), 15);
  lastTickMs = now;

  try {
    const idleState = await chrome.idle.queryState(60);
    if (idleState !== "active") return;

    const win = await chrome.windows.getLastFocused();
    if (!win || !win.focused) return;

    const tabs = await chrome.tabs.query({ active: true, windowId: win.id });
    const tab = tabs[0];
    if (!tab || !tab.url) return;

    const domain = normalizeDomain(tab.url);
    if (!domain) return;

    const stats = await getDayStats();
    stats.totalSeconds += deltaSec;
    stats.domains[domain] = (stats.domains[domain] || 0) + deltaSec;
    await saveDayStats(stats);

    // Check daily site time limit
    const settings = await getSettings();
    if (settings.limitsEnabled && settings.siteLimits[domain]) {
      const limitSec = Number(settings.siteLimits[domain]) * 60;
      const snoozeUntil = stats.snoozedUntil?.[domain] || 0;
      if (limitSec > 0 && stats.domains[domain] >= limitSec && Date.now() > snoozeUntil) {
        chrome.tabs.sendMessage(tab.id, {
          type: "LIMIT_REACHED",
          domain,
          usedMinutes: Math.floor(stats.domains[domain] / 60),
          limitMinutes: settings.siteLimits[domain]
        }).catch(() => {});
      }
    }
  } catch (e) {}
}

setInterval(recordScreenTime, 5000);
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "tholvex_tick") recordScreenTime();
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    if (!msg || !msg.type) return sendResponse({ ok: false });

    if (msg.type === "GET_STATE") {
      const settings = await getSettings();
      const stats = await getDayStats();
      return sendResponse({ ok: true, settings, stats });
    }

    if (msg.type === "INCREMENT_REEL") {
      const stats = await getDayStats();
      const p = msg.platform || "youtube";
      stats.reelsTotal = (stats.reelsTotal || 0) + 1;
      stats.reelsByPlatform[p] = (stats.reelsByPlatform[p] || 0) + 1;
      await saveDayStats(stats);
      return sendResponse({ ok: true, reelsTotal: stats.reelsTotal });
    }

    if (msg.type === "INCREMENT_AD") {
      const stats = await getDayStats();
      stats.adsBlocked = (stats.adsBlocked || 0) + (msg.count || 1);
      await saveDayStats(stats);
      return sendResponse({ ok: true, adsBlocked: stats.adsBlocked });
    }

    if (msg.type === "SNOOZE_LIMIT") {
      const stats = await getDayStats();
      const domain = msg.domain;
      if (domain) {
        stats.snoozedUntil = stats.snoozedUntil || {};
        stats.snoozedUntil[domain] = Date.now() + (msg.minutes || 5) * 60 * 1000;
        await saveDayStats(stats);
      }
      return sendResponse({ ok: true });
    }

    if (msg.type === "CLOSE_MY_TAB" && sender.tab?.id) {
      chrome.tabs.remove(sender.tab.id).catch(() => {});
      return sendResponse({ ok: true });
    }

    if (msg.type === "GET_HISTORY") {
      const days = [];
      for (let i = 0; i < 7; i++) {
        const d = new Date();
        d.setDate(d.getDate() - i);
        const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
        days.push(await getDayStats(key));
      }
      return sendResponse({ ok: true, days });
    }

    if (msg.type === "RESET_TODAY") {
      await chrome.storage.local.remove(`stats_${todayKey()}`);
      return sendResponse({ ok: true });
    }

    sendResponse({ ok: false });
  })();
  return true;
});
