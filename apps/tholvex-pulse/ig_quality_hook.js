(() => {
  const LS_MAX_KEY = "tholvex_always_max_quality";
  const LS_PREF_KEY = "tholvex_preferred_quality";

  function getQualityMode() {
    try {
      const maxOn = localStorage.getItem(LS_MAX_KEY);
      const pref = localStorage.getItem(LS_PREF_KEY) || "auto";
      if (maxOn === null || maxOn === "true") return "max";
      return pref; // "auto", "1080", "720", "480", "360"
    } catch (e) {
      return "max";
    }
  }

  // Hint high-speed 4G connection so Meta/Instagram never throttles initial stream quality
  try {
    if (navigator.connection) {
      Object.defineProperty(navigator.connection, "effectiveType", { get: () => "4g", configurable: true });
      Object.defineProperty(navigator.connection, "downlink", { get: () => 50, configurable: true });
      Object.defineProperty(navigator.connection, "saveData", { get: () => false, configurable: true });
    }
  } catch (e) {}

  window.addEventListener("message", (ev) => {
    if (ev.source !== window || !ev.data || ev.data.source !== "THOLVEX_PULSE_CFG") return;
    try {
      if (typeof ev.data.alwaysMaxQuality === "boolean") {
        localStorage.setItem(LS_MAX_KEY, String(ev.data.alwaysMaxQuality));
      }
      if (ev.data.preferredQuality) {
        localStorage.setItem(LS_PREF_KEY, String(ev.data.preferredQuality));
      }
    } catch (e) {}
  });

  function emitTracks(tracks) {
    if (!tracks || !tracks.length) return;
    try {
      window.postMessage({ source: "THOLVEX_IG_HOOK", type: "TRACKS", tracks }, "*");
    } catch (e) {}
  }

  function pickTrackIndex(items, mode, getHeight, getBw) {
    if (!items.length || mode === "auto") return -1;
    if (mode === "max") {
      let bestIdx = 0;
      let bestScore = -1;
      items.forEach((it, idx) => {
        const score = (getHeight(it) || 0) * 100000000 + (getBw(it) || 0);
        if (score > bestScore) {
          bestScore = score;
          bestIdx = idx;
        }
      });
      return bestIdx;
    }
    const targetH = parseInt(mode, 10);
    if (!targetH) return -1;
    let bestIdx = 0;
    let bestDiff = Infinity;
    items.forEach((it, idx) => {
      const h = getHeight(it) || 0;
      const diff = Math.abs(h - targetH);
      if (diff < bestDiff) {
        bestDiff = diff;
        bestIdx = idx;
      }
    });
    return bestIdx;
  }

  function processDashMpd(mpdXml) {
    if (!mpdXml || typeof mpdXml !== "string" || !mpdXml.includes("<AdaptationSet")) return mpdXml;
    const mode = getQualityMode();

    try {
      const parser = new DOMParser();
      const doc = parser.parseFromString(mpdXml, "application/xml");
      if (doc.querySelector("parsererror")) return mpdXml;

      const sets = Array.from(doc.querySelectorAll("AdaptationSet"));
      let modified = false;
      const discovered = [];

      for (const aset of sets) {
        const mime = (aset.getAttribute("mimeType") || aset.getAttribute("contentType") || "").toLowerCase();
        const reps = Array.from(aset.querySelectorAll(":scope > Representation"));
        if (!reps.length) continue;

        const isVideo = mime.includes("video") || reps.some(r => (r.getAttribute("mimeType") || "").includes("video") || r.hasAttribute("height"));
        if (!isVideo) continue;

        for (const r of reps) {
          const h = parseInt(r.getAttribute("height") || "0", 10);
          const w = parseInt(r.getAttribute("width") || "0", 10);
          const bw = parseInt(r.getAttribute("bandwidth") || "0", 10);
          const baseEl = r.querySelector("BaseURL");
          const url = baseEl ? (baseEl.textContent || "").trim() : "";
          if (h > 0) {
            discovered.push({ height: h, width: w, bandwidth: bw, url });
          }
        }

        if (mode !== "auto" && reps.length > 1) {
          const keepIdx = pickTrackIndex(
            reps,
            mode,
            r => Math.min(parseInt(r.getAttribute("height") || "0", 10), parseInt(r.getAttribute("width") || "99999", 10)) || parseInt(r.getAttribute("height") || "0", 10),
            r => parseInt(r.getAttribute("bandwidth") || "0", 10)
          );
          if (keepIdx >= 0) {
            reps.forEach((r, idx) => {
              if (idx !== keepIdx) {
                r.remove();
                modified = true;
              }
            });
          }
        }
      }

      if (discovered.length) emitTracks(discovered);
      if (modified) {
        return new XMLSerializer().serializeToString(doc);
      }
    } catch (e) {}
    return mpdXml;
  }

  function processJsonTree(obj, depth = 0) {
    if (!obj || typeof obj !== "object" || depth > 14) return false;
    let changed = false;
    const mode = getQualityMode();

    if (Array.isArray(obj)) {
      for (const item of obj) {
        if (processJsonTree(item, depth + 1)) changed = true;
      }
      return changed;
    }

    // 1. DASH manifest string fields used by Instagram & Facebook
    for (const key of ("video_dash_manifest", "dash_manifest", "playable_url_dash_manifest")) {
      if (typeof obj[key] === "string" && obj[key].includes("<AdaptationSet")) {
        const updated = processDashMpd(obj[key]);
        if (updated !== obj[key]) {
          obj[key] = updated;
          changed = true;
        }
      }
    }

    // 2. video_versions array used by Instagram Reels/Feed
    if (Array.isArray(obj.video_versions) && obj.video_versions.length > 0) {
      const vers = obj.video_versions;
      const tracks = vers.map(v => ({
        height: Math.min(v.height || 0, v.width || 0) || v.height || 0,
        width: v.width || 0,
        bandwidth: 0,
        url: v.url || ""
      })).filter(t => t.height > 0);
      if (tracks.length) emitTracks(tracks);

      if (mode !== "auto" && vers.length > 1) {
        const keepIdx = pickTrackIndex(
          vers,
          mode,
          v => Math.min(v.height || 0, v.width || 99999) || v.height || 0,
          v => (v.width || 0) * (v.height || 0)
        );
        if (keepIdx >= 0) {
          obj.video_versions = [vers[keepIdx]];
          changed = true;
        }
      }
    }

    // 3. Facebook progressive HD/SD url swap when max mode is on
    if (mode === "max" && typeof obj.playable_url_quality_hd === "string" && obj.playable_url_quality_hd) {
      if (obj.playable_url && obj.playable_url !== obj.playable_url_quality_hd) {
        obj.playable_url = obj.playable_url_quality_hd;
        changed = true;
      }
    }

    for (const k of Object.keys(obj)) {
      if (k === "video_versions" || k === "video_dash_manifest" || k === "dash_manifest") continue;
      if (typeof obj[k] === "object" && obj[k] !== null) {
        if (processJsonTree(obj[k], depth + 1)) changed = true;
      }
    }
    return changed;
  }

  function transformResponseText(text) {
    if (!text || typeof text !== "string") return text;
    const trimmed = text.trim();
    if (trimmed.startsWith("<MPD") || (trimmed.startsWith("<?xml") && trimmed.includes("<AdaptationSet"))) {
      return processDashMpd(text);
    }
    if (!text.includes("video_dash_manifest") && !text.includes("video_versions") && !text.includes("playable_url_quality_hd") && !text.includes("dash_manifest")) {
      return text;
    }

    // Handle Instagram/Facebook "for (;;);" prefix or newline-delimited JSON
    let prefix = "";
    let body = text;
    if (body.startsWith("for (;;);")) {
      prefix = "for (;;);";
      body = body.slice(9);
    }

    try {
      const parsed = JSON.parse(body);
      if (processJsonTree(parsed)) {
        return prefix + JSON.stringify(parsed);
      }
      return text;
    } catch (e) {
      // Try line-by-line JSON (Facebook GraphQL batched chunks)
      const lines = body.split("\n");
      if (lines.length > 1) {
        let anyChanged = false;
        const outLines = lines.map(line => {
          const t = line.trim();
          if (!t.startsWith("{")) return line;
          try {
            const p = JSON.parse(t);
            if (processJsonTree(p)) {
              anyChanged = true;
              return JSON.stringify(p);
            }
          } catch (err) {}
          return line;
        });
        if (anyChanged) return prefix + outLines.join("\n");
      }
    }
    return text;
  }

  // Hook window.fetch
  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const res = await origFetch.apply(this, args);
    try {
      const ct = (res.headers.get("content-type") || "").toLowerCase();
      if (ct.includes("json") || ct.includes("text") || ct.includes("xml") || ct.includes("dash")) {
        const clone = res.clone();
        const txt = await clone.text();
        const modded = transformResponseText(txt);
        if (modded !== txt) {
          return new Response(modded, {
            status: res.status,
            statusText: res.statusText,
            headers: res.headers
          });
        }
      }
    } catch (e) {}
    return res;
  };

  // Hook XMLHttpRequest
  const origOpen = XMLHttpRequest.prototype.open;
  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this._tholvexUrl = String(url || "");
    return origOpen.call(this, method, url, ...rest);
  };
  XMLHttpRequest.prototype.send = function (...args) {
    this.addEventListener("readystatechange", function () {
      if (this.readyState === 4 && (!this.responseType || this.responseType === "text")) {
        try {
          const orig = this.responseText;
          const modded = transformResponseText(orig);
          if (modded !== orig) {
            Object.defineProperty(this, "responseText", { value: modded, configurable: true });
            Object.defineProperty(this, "response", { value: modded, configurable: true });
          }
        } catch (e) {}
      }
    });
    return origSend.apply(this, args);
  };
})();
