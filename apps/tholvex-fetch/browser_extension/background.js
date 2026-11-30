const API_BASE = "http://127.0.0.1:18765";

chrome.runtime.onInstalled.addListener(() => {
  chrome.storage.local.set({
    showVideoButton: true,
    interceptDownloads: true
  });

  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "tholvex-download",
      title: "Download with Tholvex Fetch",
      contexts: ["link", "image", "video", "audio", "page"]
    });
  });
});

async function isAppRunning() {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 700);
    const res = await fetch(`${API_BASE}/api/ping`, { signal: controller.signal });
    clearTimeout(timer);
    return res.ok;
  } catch (e) {
    return false;
  }
}

async function getCookieHeader(url) {
  try {
    const cookies = await chrome.cookies.getAll({ url });
    if (!cookies || !cookies.length) return "";
    return cookies.map(c => `${c.name}=${c.value}`).join("; ");
  } catch (e) {
    return "";
  }
}

async function sendToApp(payload) {
  try {
    const res = await fetch(`${API_BASE}/api/capture`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    return res.ok;
  } catch (e) {
    return false;
  }
}

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== "tholvex-download") return;
  const targetUrl = info.linkUrl || info.srcUrl || info.pageUrl || (tab && tab.url);
  if (!targetUrl) return;
  let mode = "";
  if (info.mediaType === "image") mode = "image_gallery";
  else if (info.mediaType === "audio") mode = "audio_mp3";
  const cookies = await getCookieHeader(targetUrl);
  await sendToApp({
    url: targetUrl,
    mode,
    auto_start: false,
    cookies,
    referrer: info.pageUrl || (tab && tab.url) || "",
    user_agent: navigator.userAgent
  });
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.type === "CAPTURE_URL") {
    getCookieHeader(msg.url).then(cookies => {
      sendToApp({
        url: msg.url,
        mode: msg.mode || "",
        auto_start: !!msg.autoStart,
        cookies,
        referrer: (sender.tab && sender.tab.url) || "",
        user_agent: navigator.userAgent
      }).then(ok => sendResponse({ ok }));
    });
    return true;
  }
});

// Intercept direct browser file downloads WITH session cookies & real filename
chrome.downloads.onCreated.addListener(async (item) => {
  if (!item || !item.url) return;
  const targetUrl = item.finalUrl || item.url;
  if (!targetUrl.startsWith("http://") && !targetUrl.startsWith("https://")) return;
  if (targetUrl.startsWith(API_BASE)) return;

  const prefs = await chrome.storage.local.get({ interceptDownloads: true });
  if (!prefs.interceptDownloads) return;

  const running = await isAppRunning();
  if (!running) return;

  const cookies = await getCookieHeader(targetUrl);
  let suggestedName = "";
  if (item.filename) {
    suggestedName = item.filename.split(/[\\/]/).pop() || "";
  }

  const sent = await sendToApp({
    url: targetUrl,
    mode: "direct_file",
    auto_start: true,
    filename: suggestedName,
    cookies,
    referrer: item.referrer || "",
    user_agent: navigator.userAgent
  });

  if (sent) {
    chrome.downloads.cancel(item.id, () => {
      chrome.downloads.erase({ id: item.id });
    });
  }
});
