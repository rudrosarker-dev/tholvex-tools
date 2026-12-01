(() => {
  const HOST = location.hostname.replace(/^www\./, "").toLowerCase();
  let settings = null;
  let stats = null;
  let lastCountedKey = "";
  let lastScrollAt = 0;
  let scrollPending = false;
  let widgetEl = null;
  let widgetCollapsed = false;
  let limitOverlayEl = null;
  const boundVideos = new WeakSet();
  let latestTracks = [];

  function syncQualityToPageHook() {
    if (!settings) return;
    const alwaysMax = settings.alwaysMaxQuality !== false;
    const pref = settings.preferredQuality || (alwaysMax ? "max" : "auto");
    try {
      localStorage.setItem("tholvex_always_max_quality", String(alwaysMax));
      localStorage.setItem("tholvex_preferred_quality", String(pref));
    } catch (e) {}
    window.postMessage({
      source: "THOLVEX_PULSE_CFG",
      alwaysMaxQuality: alwaysMax,
      preferredQuality: pref
    }, "*");
  }

  window.addEventListener("message", (ev) => {
    if (ev.source !== window || !ev.data || ev.data.source !== "THOLVEX_IG_HOOK") return;
    if (ev.data.type === "TRACKS" && Array.isArray(ev.data.tracks)) {
      latestTracks = ev.data.tracks;
    }
  });

  const prevTimeMap = new WeakMap();

  function detectPlatform() {
    if (HOST.includes("youtube.com")) return "youtube";
    if (HOST.includes("facebook.com")) return "facebook";
    if (HOST.includes("instagram.com")) return "instagram";
    if (HOST.includes("tiktok.com")) return "tiktok";
    return "other";
  }

  const PLATFORM = detectPlatform();

  function isShortFormPage() {
    const p = location.pathname.toLowerCase();
    if (PLATFORM === "youtube") return p.startsWith("/shorts");
    if (PLATFORM === "facebook") return p.includes("/reel") || p.includes("/reels");
    if (PLATFORM === "instagram") return p.includes("/reel") || p.includes("/reels");
    if (PLATFORM === "tiktok") return true;
    return false;
  }

  function isUserTyping() {
    if (document.hidden) return false;
    const el = document.activeElement;
    if (!el) return false;
    const tag = (el.tagName || "").toLowerCase();
    return tag === "input" || tag === "textarea" || el.isContentEditable;
  }

  function formatMins(sec) {
    const m = Math.floor((sec || 0) / 60);
    if (m < 60) return `${m}m`;
    const h = Math.floor(m / 60);
    const rm = m % 60;
    return `${h}h ${rm}m`;
  }

  // ==================== FOCUS MODE CSS ====================
  function syncFocusCSS() {
    const id = "tholvex-pulse-focus-css";
    let style = document.getElementById(id);
    if (!settings?.focusMode) {
      if (style) style.remove();
      return;
    }
    if (!style) {
      style = document.createElement("style");
      style.id = id;
      document.documentElement.appendChild(style);
    }
    style.textContent = `
      ytd-reel-shelf-renderer, ytd-rich-section-renderer[is-shorts], #secondary ytd-watch-next-secondary-results-renderer,
      a[href*="/shorts"], a[href*="/reels"], [aria-label*="Reels" i] {
        display: none !important;
      }
    `;
  }

  // ==================== AD BLOCKER & AUTO-SKIP ====================
  function runAdBlocker() {
    if (!settings?.adBlocker) return;
    let blockedNow = 0;

    if (PLATFORM === "youtube") {
      const player = document.querySelector(".html5-video-player");
      if (player && player.classList.contains("ad-showing")) {
        const skipBtn = document.querySelector(
          ".ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern, button[class*='skip-ad']"
        );
        if (skipBtn) {
          skipBtn.click();
          blockedNow++;
        } else {
          const v = player.querySelector("video");
          if (v && Number.isFinite(v.duration) && v.duration > 0) {
            v.muted = true;
            try { v.playbackRate = 16; } catch (e) {}
            if (v.currentTime < v.duration - 0.1) {
              try { v.currentTime = v.duration; } catch (e) {}
            }
            blockedNow++;
          }
        }
      }
      document.querySelectorAll(
        "ytd-ad-slot-renderer, ytd-in-feed-ad-layout-renderer, #masthead-ad, .ytp-ad-overlay-container, #player-ads"
      ).forEach(el => {
        if (el.style.display !== "none") {
          el.style.display = "none";
          blockedNow++;
        }
      });
    }

    if (PLATFORM === "facebook") {
      document.querySelectorAll('[data-pagelet*="RightRail"] a[href*="/ads/"]').forEach(a => {
        const card = a.closest("div");
        if (card && card.style.display !== "none") {
          card.style.display = "none";
          blockedNow++;
        }
      });
      document.querySelectorAll('div[role="article"]').forEach(art => {
        if (art.dataset.tholvexChecked) return;
        const txt = art.innerText || "";
        if (/\bSponsored\b|স্পনসরড/.test(txt.slice(0, 260))) {
          art.style.display = "none";
          art.dataset.tholvexChecked = "1";
          blockedNow++;
        }
      });
    }

    document.querySelectorAll(
      'ins.adsbygoogle, [id^="google_ads_iframe"], [id^="taboola-"], .OUTBRAIN, [class*="ad-banner"]'
    ).forEach(el => {
      if (el.style.display !== "none") {
        el.style.display = "none";
        blockedNow++;
      }
    });

    if (blockedNow > 0) {
      chrome.runtime.sendMessage({ type: "INCREMENT_AD", count: blockedNow }).catch(() => {});
    }
  }

  // ==================== SMART NEXT VIDEO TRIGGER (WORKS IN BACKGROUND TABS TOO!) ====================
  function findScrollableParent(el) {
    let cur = el ? el.parentElement : null;
    while (cur && cur !== document.body && cur !== document.documentElement) {
      const st = getComputedStyle(cur);
      if ((st.overflowY === "auto" || st.overflowY === "scroll") && cur.scrollHeight > cur.clientHeight + 80) {
        return cur;
      }
      cur = cur.parentElement;
    }
    return document.scrollingElement || document.documentElement;
  }

  let lastScrolledKey = "";

  function getVideoKey(v) {
    return `${PLATFORM}|${location.pathname}|${v ? (v.currentSrc || v.src || "") : ""}`;
  }

  function clickFacebookNext() {
    const selectors = [
      '[aria-label="Next Card" i]',
      '[aria-label="Next card" i]',
      '[aria-label="Next video" i]',
      '[aria-label="Next reel" i]',
      'div[role="button"][aria-label*="Next" i]',
      'button[aria-label*="Next" i]',
      '[aria-label*="পরবর্তী"]'
    ];
    for (const sel of selectors) {
      const btn = document.querySelector(sel);
      if (btn) {
        btn.click(); // Single clean click ONLY (never double-fires React)
        return true;
      }
    }
    return false;
  }

  function scrollInstagramNext(activeVideo) {
    const allVideos = Array.from(document.querySelectorAll("video")).filter(v => {
      const r = v.getBoundingClientRect();
      return r.width > 120 && r.height > 120;
    });
    if (activeVideo) {
      const curRect = activeVideo.getBoundingClientRect();
      const nextVid = allVideos.find(v => v !== activeVideo && v.getBoundingClientRect().top > curRect.top + 80);
      if (nextVid) {
        nextVid.scrollIntoView({ behavior: "smooth", block: "center" });
        return true;
      }
    }
    const scroller = findScrollableParent(activeVideo);
    if (scroller) {
      const step = Math.max(scroller.clientHeight || window.innerHeight, 600);
      scroller.scrollBy({ top: step, behavior: "smooth" });
      return true;
    }
    const downSvg = document.querySelector('svg[aria-label*="Down" i], svg[aria-label*="Next" i]');
    if (downSvg && downSvg.closest("button")) {
      downSvg.closest("button").click();
      return true;
    }
    return false;
  }

  function scrollToNextShort(activeVideo) {
    if (Date.now() - lastScrollAt < 2800) return;
    if (settings?.pauseOnComment && isUserTyping()) return;

    const vKey = getVideoKey(activeVideo);
    if (vKey && vKey === lastScrolledKey) return;

    lastScrollAt = Date.now();
    lastScrolledKey = vKey;

    if (PLATFORM === "youtube") {
      const nextBtn = document.querySelector("#navigation-button-down button, ytd-shorts button[aria-label*='Next' i]");
      if (nextBtn) { nextBtn.click(); return; }
    } else if (PLATFORM === "facebook") {
      if (clickFacebookNext()) return;
    } else if (PLATFORM === "instagram") {
      if (scrollInstagramNext(activeVideo)) return;
    } else if (PLATFORM === "tiktok") {
      const nextBtn = document.querySelector('[data-e2e="arrow-right"], button[aria-label*="Next" i]');
      if (nextBtn) { nextBtn.click(); return; }
    }

    if (!document.hidden) {
      document.dispatchEvent(new KeyboardEvent("keydown", {
        key: "ArrowDown", code: "ArrowDown", keyCode: 40, which: 40, bubbles: true
      }));
    }
  }

  function triggerScrollWithDelay(video) {
    if (scrollPending) return;
    if (Date.now() - lastScrollAt < 2800) return;
    const vKey = getVideoKey(video);
    if (vKey && vKey === lastScrolledKey) return;

    scrollPending = true;
    const delayMs = Math.max(0, Number(settings?.autoScrollDelaySec || 0) * 1000);
    if (delayMs === 0) {
      scrollPending = false;
      scrollToNextShort(video);
    } else {
      setTimeout(() => {
        scrollPending = false;
        if (video === findActiveVideo()) {
          scrollToNextShort(video);
        }
      }, delayMs);
    }
  }

  function bindVideoListeners(v) {
    if (boundVideos.has(v)) return;
    boundVideos.add(v);

    v.addEventListener("ended", () => {
      if (!isShortFormPage()) return;
      if (!settings?.autoScroll || !settings.platforms?.[PLATFORM]) return;
      if (v !== findActiveVideo()) return;
      triggerScrollWithDelay(v);
    });

    v.addEventListener("timeupdate", () => {
      if (!isShortFormPage()) return;
      if (!settings?.autoScroll || !settings.platforms?.[PLATFORM]) return;
      if (v.paused || !Number.isFinite(v.duration) || v.duration <= 2.0) return;
      if (v.currentTime < 1.2) return; // Never scroll a freshly started video
      if (v !== findActiveVideo()) return; // Ignore preloaded/off-screen videos

      const remaining = v.duration - v.currentTime;
      if (remaining <= 0.30) {
        triggerScrollWithDelay(v);
      }
    });
  }

  // Optional: Pause reel when switching away to another tab if user enabled it
  document.addEventListener("visibilitychange", () => {
    if (!isShortFormPage() || !settings) return;
    if (document.hidden && settings.pauseOnTabSwitch) {
      document.querySelectorAll("video").forEach(v => {
        if (!v.paused) {
          v.dataset.tholvexPausedByTab = "1";
          v.pause();
        }
      });
    } else if (!document.hidden && settings.pauseOnTabSwitch) {
      document.querySelectorAll("video[data-tholvex-paused-by-tab='1']").forEach(v => {
        delete v.dataset.tholvexPausedByTab;
        v.play().catch(() => {});
      });
    }
  });

  function findActiveVideo() {
    const videos = Array.from(document.querySelectorAll("video"));
    videos.forEach(bindVideoListeners);

    let best = null;
    let bestArea = 0;
    for (const v of videos) {
      if (v.readyState < 2 || v.paused) continue;
      const r = v.getBoundingClientRect();
      if (r.width < 120 || r.height < 120) continue;
      if (document.hidden) {
        return v; // In background tab, return the actively playing video directly
      }
      const visibleH = Math.min(r.bottom, window.innerHeight) - Math.max(r.top, 0);
      const visibleW = Math.min(r.right, window.innerWidth) - Math.max(r.left, 0);
      if (visibleH <= 0 || visibleW <= 0) continue;
      const area = visibleH * visibleW;
      if (area > bestArea) {
        best = v;
        bestArea = area;
      }
    }
    return best;
  }

  // ==================== REELS COUNTER + AUTO-SCROLLER LOOP ====================
  function monitorShortForm() {
    if (!isShortFormPage()) {
      if (widgetEl) widgetEl.style.display = "none";
      return;
    }

    const v = findActiveVideo();

    const targetSpeed = Number(settings?.playbackSpeed || 1.0);
    if (v && Math.abs(v.playbackRate - targetSpeed) > 0.02) {
      try { v.playbackRate = targetSpeed; } catch (e) {}
    }

    if (settings?.reelsCounter && v) {
      const uniqueKey = `${PLATFORM}|${location.pathname}|${v.currentSrc || ""}`;
      if (uniqueKey !== lastCountedKey) {
        lastCountedKey = uniqueKey;
        chrome.runtime.sendMessage({ type: "INCREMENT_REEL", platform: PLATFORM }, (resp) => {
          if (resp?.ok && stats) {
            stats.reelsTotal = resp.reelsTotal;
            updateWidgetUI();
          }
        });
      }
    }

    if (settings?.showFloatingWidget) {
      ensureWidget();
      updateWidgetUI();
    } else if (widgetEl) {
      widgetEl.style.display = "none";
    }
  }

  // ==================== DRAGGABLE & COLLAPSIBLE FLOATING MINI WIDGET ====================
  function makeDraggable(el, handle) {
    let dragging = false;
    let offsetX = 0;
    let offsetY = 0;

    handle.addEventListener("mousedown", (e) => {
      if (e.target.tagName === "BUTTON") return;
      dragging = true;
      const rect = el.getBoundingClientRect();
      offsetX = e.clientX - rect.left;
      offsetY = e.clientY - rect.top;
      el.style.right = "auto";
      el.style.bottom = "auto";
      el.style.left = `${rect.left}px`;
      el.style.top = `${rect.top}px`;
      handle.style.cursor = "grabbing";
      e.preventDefault();
    });

    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      const x = Math.max(8, Math.min(window.innerWidth - el.offsetWidth - 8, e.clientX - offsetX));
      const y = Math.max(8, Math.min(window.innerHeight - el.offsetHeight - 8, e.clientY - offsetY));
      el.style.left = `${x}px`;
      el.style.top = `${y}px`;
    });

    window.addEventListener("mouseup", () => {
      if (!dragging) return;
      dragging = false;
      handle.style.cursor = "grab";
      const posKey = `widgetPos_${PLATFORM}`;
      chrome.storage.local.set({ [posKey]: { left: el.style.left, top: el.style.top } });
    });
  }

  function ensureWidget() {
    if (widgetEl) {
      widgetEl.style.display = "flex";
      return;
    }
    widgetEl = document.createElement("div");
    widgetEl.id = "tholvex-pulse-widget";
    Object.assign(widgetEl.style, {
      position: "fixed",
      right: "20px",
      top: "74px",
      zIndex: "2147483646",
      background: "rgba(255,255,255,0.95)",
      color: "#181717",
      borderRadius: "18px",
      padding: "10px 12px",
      boxShadow: "0 12px 28px rgba(24,23,23,0.20), 0 2px 6px rgba(24,23,23,0.08), inset 0 2px 0 rgba(255,255,255,0.95)",
      border: "1.5px solid #EDE7D6",
      fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif",
      display: "flex",
      flexDirection: "column",
      gap: "7px",
      minWidth: "152px",
      backdropFilter: "blur(10px)",
      userSelect: "none"
    });

    widgetEl.innerHTML = `
      <div id="tp-drag-handle" title="Drag anywhere" style="display:flex;justify-content:space-between;align-items:center;gap:8px;cursor:grab;">
        <span style="font-size:11px;font-weight:800;color:#6E6A62;">⋮⋮ Pulse</span>
        <div style="display:flex;gap:4px;">
          <button id="tp-toggle-scroll" style="border:none;border-radius:999px;padding:3px 9px;font-size:10px;font-weight:800;cursor:pointer;color:#fff;background:#1EA866;">ON</button>
          <button id="tp-min-btn" title="Minimize / Expand" style="border:none;border-radius:999px;padding:3px 7px;font-size:10px;font-weight:800;cursor:pointer;background:#EDE7D6;color:#181717;">—</button>
        </div>
      </div>
      <div id="tp-body" style="display:flex;flex-direction:column;gap:7px;">
        <div style="display:flex;gap:5px;flex-wrap:wrap;">
          <span id="tp-reels-pill" style="background:linear-gradient(180deg,#F8BF58,#EAA02C);color:#181717;border-radius:999px;padding:3px 8px;font-size:10.5px;font-weight:800;">Reels: 0</span>
          <span id="tp-timer-pill" style="background:linear-gradient(180deg,#3F43EC,#2528C8);color:#fff;border-radius:999px;padding:3px 8px;font-size:10.5px;font-weight:800;">0m</span>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:5px;">
          <button id="tp-speed-btn" style="flex:1;border:none;border-radius:999px;padding:4px 8px;font-size:10.5px;font-weight:800;cursor:pointer;background:#EDE7D6;color:#181717;">Speed: 1x</button>
          <button id="tp-hide-btn" title="Hide" style="border:none;border-radius:999px;padding:4px 7px;font-size:10px;font-weight:800;cursor:pointer;background:#F7F3E8;color:#6E6A62;">✕</button>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">
          <button id="tp-maxhd-btn" title="Always Max Quality ON/OFF" style="flex:1;border:none;border-radius:999px;padding:4px 7px;font-size:10px;font-weight:800;cursor:pointer;background:#1EA866;color:#fff;">Max HD: ON</button>
          <button id="tp-pip-btn" title="Picture-in-Picture" style="border:none;border-radius:999px;padding:4px 8px;font-size:10px;font-weight:800;cursor:pointer;background:#EDE7D6;color:#181717;">PiP</button>
          <button id="tp-fs-btn" title="Fullscreen Video" style="border:none;border-radius:999px;padding:4px 8px;font-size:10px;font-weight:800;cursor:pointer;background:#EDE7D6;color:#181717;">⛶</button>
        </div>
        <div style="display:flex;align-items:center;gap:5px;">
          <select id="tp-qual-sel" title="Select Video Quality" style="flex:1;border:1px solid #DDD6C5;border-radius:999px;padding:3px 8px;font-size:10.5px;font-weight:800;background:#F7F3E8;color:#181717;cursor:pointer;outline:none;">
            <option value="max">Quality: Max (Auto)</option>
            <option value="1080">1080p HD</option>
            <option value="720">720p HD</option>
            <option value="480">480p SD</option>
            <option value="360">360p</option>
            <option value="auto">Auto (Default)</option>
          </select>
        </div>
      </div>
    `;

    document.documentElement.appendChild(widgetEl);
    makeDraggable(widgetEl, widgetEl.querySelector("#tp-drag-handle"));

    const posKey = `widgetPos_${PLATFORM}`;
    chrome.storage.local.get({ [posKey]: null }, (res) => {
      const saved = res[posKey];
      if (saved && saved.left && saved.top) {
        widgetEl.style.right = "auto";
        widgetEl.style.left = saved.left;
        widgetEl.style.top = saved.top;
      }
    });

    widgetEl.querySelector("#tp-toggle-scroll").addEventListener("click", async () => {
      settings.autoScroll = !settings.autoScroll;
      await chrome.storage.local.set({ settings });
      updateWidgetUI();
    });

    widgetEl.querySelector("#tp-min-btn").addEventListener("click", () => {
      widgetCollapsed = !widgetCollapsed;
      widgetEl.querySelector("#tp-body").style.display = widgetCollapsed ? "none" : "flex";
      widgetEl.querySelector("#tp-min-btn").textContent = widgetCollapsed ? "+" : "—";
    });

    widgetEl.querySelector("#tp-speed-btn").addEventListener("click", async () => {
      const steps = [1.0, 1.5, 2.0];
      const cur = Number(settings.playbackSpeed || 1.0);
      const idx = steps.indexOf(cur);
      const nextSpd = steps[(idx + 1) % steps.length];
      settings.playbackSpeed = nextSpd;
      document.querySelectorAll("video").forEach(vid => {
        try { vid.playbackRate = nextSpd; } catch (e) {}
      });
      await chrome.storage.local.set({ settings });
      updateWidgetUI();
    });

    widgetEl.querySelector("#tp-hide-btn").addEventListener("click", () => {
      widgetEl.style.display = "none";
    });

    function getBestVisibleVideo() {
      const playing = findActiveVideo();
      if (playing) return playing;
      const vids = Array.from(document.querySelectorAll("video")).filter(v => {
        const r = v.getBoundingClientRect();
        return r.width > 120 && r.height > 120 && r.bottom > 0 && r.top < window.innerHeight;
      });
      return vids[0] || null;
    }

    function applyImmediateQualitySwitch(targetMode) {
      const vid = getBestVisibleVideo();
      if (!vid) return;

      // If current video uses a direct URL (not blob MSE) and we captured a matching track URL, swap instantly at exact timestamp!
      if (vid.src && !vid.src.startsWith("blob:") && latestTracks.length) {
        let chosen = null;
        if (targetMode === "max") {
          chosen = [...latestTracks].sort((a, b) => (b.height - a.height) || (b.bandwidth - a.bandwidth))[0];
        } else if (targetMode !== "auto") {
          const th = parseInt(targetMode, 10);
          chosen = [...latestTracks].sort((a, b) => Math.abs(a.height - th) - Math.abs(b.height - th))[0];
        }
        if (chosen && chosen.url && chosen.url !== vid.src) {
          const t = vid.currentTime || 0;
          const wasPlaying = !vid.paused;
          vid.src = chosen.url;
          vid.currentTime = t;
          if (wasPlaying) vid.play().catch(() => {});
        }
      }
    }

    widgetEl.querySelector("#tp-maxhd-btn").addEventListener("click", async () => {
      const nextMax = !(settings.alwaysMaxQuality !== false);
      settings.alwaysMaxQuality = nextMax;
      settings.preferredQuality = nextMax ? "max" : "auto";
      syncQualityToPageHook();
      await chrome.storage.local.set({ settings });
      applyImmediateQualitySwitch(settings.preferredQuality);
      updateWidgetUI();
    });

    widgetEl.querySelector("#tp-qual-sel").addEventListener("change", async (e) => {
      const val = e.target.value;
      settings.preferredQuality = val;
      settings.alwaysMaxQuality = (val === "max");
      syncQualityToPageHook();
      await chrome.storage.local.set({ settings });
      applyImmediateQualitySwitch(val);
      updateWidgetUI();
    });

    widgetEl.querySelector("#tp-pip-btn").addEventListener("click", async () => {
      const vid = getBestVisibleVideo();
      if (!vid) return;
      try {
        if (document.pictureInPictureElement) await document.exitPictureInPicture();
        else await vid.requestPictureInPicture();
      } catch (e) {}
    });

    widgetEl.querySelector("#tp-fs-btn").addEventListener("click", () => {
      const vid = getBestVisibleVideo();
      if (!vid) return;
      try {
        if (document.fullscreenElement) document.exitFullscreen();
        else if (vid.requestFullscreen) vid.requestFullscreen();
      } catch (e) {}
    });
  }

  function updateWidgetUI() {
    if (!widgetEl || !settings) return;
    const btn = widgetEl.querySelector("#tp-toggle-scroll");
    const on = settings.autoScroll && settings.platforms?.[PLATFORM];
    btn.textContent = on ? "ON" : "OFF";
    btn.style.background = on ? "linear-gradient(180deg,#27BE76,#18965A)" : "#9A958A";

    widgetEl.querySelector("#tp-reels-pill").textContent = `Reels: ${stats?.reelsTotal || 0}`;
    widgetEl.querySelector("#tp-timer-pill").textContent = formatMins(stats?.domains?.[HOST] || 0);
    widgetEl.querySelector("#tp-speed-btn").textContent = `Speed: ${settings.playbackSpeed || 1}x`;
    const maxBtn = widgetEl.querySelector("#tp-maxhd-btn");
    const qSel = widgetEl.querySelector("#tp-qual-sel");
    const maxOn = settings.alwaysMaxQuality !== false;
    const av = findActiveVideo();
    const h = av ? (Math.min(av.videoHeight || 0, av.videoWidth || 0) || av.videoHeight || 0) : 0;
    const resTxt = h >= 1080 ? "1080p" : (h >= 720 ? "720p" : (h >= 480 ? `${h}p` : ""));
    if (maxBtn) {
      maxBtn.textContent = maxOn ? `Max HD: ON${resTxt ? " (" + resTxt + ")" : ""}` : `Max HD: OFF${resTxt ? " (" + resTxt + ")" : ""}`;
      maxBtn.style.background = maxOn ? "linear-gradient(180deg,#27BE76,#18965A)" : "#8F8A7F";
    }
    if (qSel && document.activeElement !== qSel) {
      qSel.value = settings.preferredQuality || (maxOn ? "max" : "auto");
    }
  }

  // ==================== DAILY TIME LIMIT OVERLAY ====================
  function showLimitOverlay(domain, usedMinutes, limitMinutes) {
    if (limitOverlayEl) return;
    limitOverlayEl = document.createElement("div");
    Object.assign(limitOverlayEl.style, {
      position: "fixed",
      inset: "0",
      zIndex: "2147483647",
      background: "radial-gradient(circle at 8% 8%, rgba(244,174,63,0.85) 0%, rgba(244,174,63,0) 45%), radial-gradient(circle at 92% 94%, rgba(45,48,218,0.85) 0%, rgba(45,48,218,0) 48%), #EDE7D6",
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      padding: "20px",
      fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif"
    });

    limitOverlayEl.innerHTML = `
      <div style="background:#FFFFFF;border-radius:26px;padding:34px 32px;max-width:440px;width:100%;text-align:center;box-shadow:0 24px 60px rgba(24,23,23,0.22);color:#181717;">
        <div style="display:inline-block;background:linear-gradient(180deg,#F25B3E,#DC3E22);color:#fff;padding:6px 14px;border-radius:999px;font-size:11px;font-weight:800;margin-bottom:14px;">THOLVEX PULSE • TIME LIMIT</div>
        <h2 style="font-size:24px;margin:0 0 8px;">Daily Limit Reached</h2>
        <p style="font-size:14.5px;color:#6E6A62;margin:0 0 22px;">
          You spent <b>${usedMinutes}m</b> on <b>${domain}</b> today (Limit: ${limitMinutes}m).
        </p>
        <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;">
          <button id="tp-close-tab" style="border:none;border-radius:999px;padding:11px 22px;background:linear-gradient(180deg,#3F43EC,#2528C8);color:#fff;font-weight:800;font-size:13px;cursor:pointer;">Close Tab &amp; Focus</button>
          <button id="tp-snooze-5" style="border:none;border-radius:999px;padding:11px 18px;background:#EDE7D6;color:#181717;font-weight:800;font-size:13px;cursor:pointer;">+5 Min Extra</button>
        </div>
      </div>
    `;

    document.documentElement.appendChild(limitOverlayEl);

    limitOverlayEl.querySelector("#tp-close-tab").addEventListener("click", () => {
      chrome.runtime.sendMessage({ type: "CLOSE_MY_TAB" });
    });
    limitOverlayEl.querySelector("#tp-snooze-5").addEventListener("click", () => {
      chrome.runtime.sendMessage({ type: "SNOOZE_LIMIT", domain, minutes: 5 });
      limitOverlayEl.remove();
      limitOverlayEl = null;
    });
  }

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg?.type === "LIMIT_REACHED") {
      showLimitOverlay(msg.domain, msg.usedMinutes, msg.limitMinutes);
    }
  });

  async function refreshState() {
    chrome.runtime.sendMessage({ type: "GET_STATE" }, (resp) => {
      if (!resp?.ok) return;
      settings = resp.settings;
      stats = resp.stats;
      syncQualityToPageHook();
      syncFocusCSS();
      updateWidgetUI();
    });
  }

  chrome.storage.onChanged.addListener((changes) => {
    if (changes.settings?.newValue) {
      settings = changes.settings.newValue;
      const spd = Number(settings.playbackSpeed || 1.0);
      document.querySelectorAll("video").forEach(vid => {
        try { vid.playbackRate = spd; } catch (e) {}
      });
      syncQualityToPageHook();
      syncFocusCSS();
      updateWidgetUI();
    }
  });


  refreshState();
  setInterval(monitorShortForm, 400);
  setInterval(runAdBlocker, 900);
  setInterval(refreshState, 15000);
})();
