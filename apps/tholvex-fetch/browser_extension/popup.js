const API_BASE = "http://127.0.0.1:18765";

async function checkStatus() {
  const pill = document.getElementById("statusPill");
  try {
    const res = await fetch(`${API_BASE}/api/ping`);
    if (res.ok) {
      pill.textContent = "Connected";
      pill.className = "dot on";
      return;
    }
  } catch (e) {}
  pill.textContent = "App Offline";
  pill.className = "dot off";
}

chrome.storage.local.get({ showVideoButton: true, interceptDownloads: true }, (res) => {
  document.getElementById("chkVideo").checked = !!res.showVideoButton;
  document.getElementById("chkIntercept").checked = !!res.interceptDownloads;
});

document.getElementById("chkVideo").addEventListener("change", (e) => {
  chrome.storage.local.set({ showVideoButton: e.target.checked });
});

document.getElementById("chkIntercept").addEventListener("change", (e) => {
  chrome.storage.local.set({ interceptDownloads: e.target.checked });
});

document.getElementById("dlCurrent").addEventListener("click", () => {
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const url = tabs[0] && tabs[0].url;
    if (!url) return;
    chrome.runtime.sendMessage({ type: "CAPTURE_URL", url }, (resp) => {
      const btn = document.getElementById("dlCurrent");
      btn.textContent = (resp && resp.ok) ? "✓ Sent to Tholvex!" : "Open TholvexFetch.exe first";
    });
  });
});

checkStatus();
