(() => {
  let enabled = true;
  chrome.storage.local.get({ showVideoButton: true }, (res) => {
    enabled = !!res.showVideoButton;
    if (enabled) scanVideos();
  });

  chrome.storage.onChanged.addListener((changes) => {
    if (changes.showVideoButton) {
      enabled = !!changes.showVideoButton.newValue;
      if (!enabled) {
        document.querySelectorAll(".tholvex-float-btn").forEach(el => el.remove());
      } else {
        scanVideos();
      }
    }
  });

  const btnMap = new WeakMap();

  function createFloatButton(video) {
    const btn = document.createElement("button");
    btn.className = "tholvex-float-btn";
    btn.textContent = "↓ Tholvex Download";
    Object.assign(btn.style, {
      position: "fixed",
      zIndex: "2147483647",
      padding: "7px 14px",
      borderRadius: "999px",
      border: "none",
      background: "linear-gradient(180deg, #F25B3E, #DC3E22)",
      color: "#FFFFFF",
      fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif",
      fontSize: "12px",
      fontWeight: "700",
      cursor: "pointer",
      boxShadow: "0 6px 16px rgba(24,23,23,0.28), inset 0 2px 1px rgba(255,255,255,0.35)",
      opacity: "0",
      pointerEvents: "none",
      transition: "opacity 0.18s ease, transform 0.15s ease"
    });

    btn.addEventListener("mouseenter", () => {
      btn.style.opacity = "1";
      btn.style.pointerEvents = "auto";
      btn.style.transform = "translateY(-1px)";
    });
    btn.addEventListener("mouseleave", () => {
      btn.style.transform = "translateY(0)";
    });

    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const targetUrl = window.location.href;
      btn.textContent = "Sending...";
      chrome.runtime.sendMessage({ type: "CAPTURE_URL", url: targetUrl, mode: "video_best" }, (resp) => {
        if (resp && resp.ok) {
          btn.textContent = "✓ Sent to Tholvex";
          btn.style.background = "linear-gradient(180deg, #27BE76, #18965A)";
        } else {
          btn.textContent = "Open TholvexFetch.exe";
        }
        setTimeout(() => {
          btn.textContent = "↓ Tholvex Download";
          btn.style.background = "linear-gradient(180deg, #F25B3E, #DC3E22)";
        }, 2000);
      });
    });

    document.documentElement.appendChild(btn);
    return btn;
  }

  function positionButton(video, btn) {
    const rect = video.getBoundingClientRect();
    if (rect.width < 220 || rect.height < 140 || rect.bottom < 0 || rect.top > window.innerHeight) {
      btn.style.opacity = "0";
      btn.style.pointerEvents = "none";
      return false;
    }
    btn.style.top = `${Math.max(8, rect.top + 12)}px`;
    btn.style.left = `${Math.min(window.innerWidth - 165, Math.max(8, rect.right - 158))}px`;
    return true;
  }

  function attachVideo(video) {
    if (btnMap.has(video)) return;
    const btn = createFloatButton(video);
    btnMap.set(video, btn);

    let hideTimer = null;
    const show = () => {
      if (!enabled) return;
      clearTimeout(hideTimer);
      if (positionButton(video, btn)) {
        btn.style.opacity = "1";
        btn.style.pointerEvents = "auto";
      }
    };
    const scheduleHide = () => {
      clearTimeout(hideTimer);
      hideTimer = setTimeout(() => {
        if (!btn.matches(":hover")) {
          btn.style.opacity = "0";
          btn.style.pointerEvents = "none";
        }
      }, 900);
    };

    video.addEventListener("mouseenter", show);
    video.addEventListener("mousemove", show);
    video.addEventListener("mouseleave", scheduleHide);
    btn.addEventListener("mouseleave", scheduleHide);
  }

  function scanVideos() {
    if (!enabled) return;
    document.querySelectorAll("video").forEach(attachVideo);
  }

  const observer = new MutationObserver(() => scanVideos());
  observer.observe(document.documentElement, { childList: true, subtree: true });
})();
