// Universal AI Proctor content script: renders non-intrusive status pill & captures page telemetry.
(() => {
  if (window.__aiProctorInjected) return;
  window.__aiProctorInjected = true;

  const INTERVIEW_HOSTS = [
    "meet.google.com",
    "zoom.us",
    "teams.microsoft.com",
    "hackerrank.com",
    "leetcode.com",
    "codesignal.com",
    "coderpad.io",
    "127.0.0.1",
    "localhost"
  ];

  const isInterviewHost = INTERVIEW_HOSTS.some((h) => location.hostname.includes(h));
  const panel = document.createElement("div");
  panel.id = "ai-proctor-panel";
  panel.style.display = "none";
  document.body.appendChild(panel);

  let currentMode = "interview";
  let sessionActive = false;

  async function update() {
    try {
      const resp = await chrome.runtime.sendMessage({ type: "GET_STATUS" });
      const showOverlay = resp?.config?.showOverlay !== false;
      const s = resp?.status;
      sessionActive = Boolean(s?.session_active);
      currentMode = s?.mode || resp?.config?.mode || "interview";

      if (!showOverlay || (!sessionActive && !isInterviewHost)) {
        panel.style.display = "none";
        return;
      }

      panel.style.display = "flex";
      if (!s) {
        panel.className = "proctor-offline";
        panel.textContent = "AI Proctor: Backend offline";
        return;
      }
      if (!sessionActive) {
        panel.className = "proctor-idle";
        panel.textContent = "AI Proctor Ready (click extension to start)";
        return;
      }

      const face = s.face_visible ? "✓" : "✗";
      const score = s.trust_score ?? 100;
      panel.className = score >= 80 ? "proctor-active" : score >= 50 ? "proctor-warn" : "proctor-bad";
      panel.textContent = `Proctor ON | Trust ${score}/100 | Face ${face} | Alerts ${s.risk_event_count ?? 0}`;
    } catch {
      panel.style.display = "none";
    }
  }

  document.addEventListener("visibilitychange", async () => {
    if (document.hidden && sessionActive) {
      await chrome.runtime.sendMessage({
        type: "BROWSER_EVENT",
        eventType: "TAB_SWITCH",
        details: `Page hidden on ${location.hostname}`
      });
    }
  });

  const handleClipboard = async (action) => {
    if (!sessionActive || currentMode !== "strict_exam") return;
    await chrome.runtime.sendMessage({
      type: "BROWSER_EVENT",
      eventType: "CLIPBOARD_EVENT",
      details: `Clipboard ${action} detected in Strict Exam mode on ${location.hostname}`
    });
  };
  document.addEventListener("copy", () => handleClipboard("copy"));
  document.addEventListener("paste", () => handleClipboard("paste"));

  document.addEventListener("fullscreenchange", async () => {
    if (!document.fullscreenElement && sessionActive && currentMode === "strict_exam") {
      await chrome.runtime.sendMessage({
        type: "BROWSER_EVENT",
        eventType: "FULLSCREEN_EXIT",
        details: `Exited fullscreen during Strict Exam mode on ${location.hostname}`
      });
    }
  });

  update();
  setInterval(update, 2000);
})();
