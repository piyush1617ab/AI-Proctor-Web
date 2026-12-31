// Local demo only. Bind each signal to the last observed active session.
(() => {
  if (window.__aiProctorInjected) return;
  window.__aiProctorInjected = true;

  let sessionId = null;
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
      sessionId = sessionActive ? s.session_id : null;
      currentMode = s?.mode || resp?.config?.mode || "interview";

      if (!showOverlay) {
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
      sessionId = null;
      panel.style.display = "none";
    }
  }

  function report(eventType) {
    if (!sessionId) return;
    chrome.runtime.sendMessage({ type: "BROWSER_EVENT", eventType, sessionId });
  }

  // Give a paired visibility change one turn to supersede blur on this page.
  let pendingBlur;
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) return;
    clearTimeout(pendingBlur);
    report("TAB_SWITCH");
  });
  window.addEventListener("blur", () => {
    if (document.hidden || !sessionId) return;
    const sid = sessionId;
    clearTimeout(pendingBlur);
    pendingBlur = setTimeout(() => {
      if (sessionId === sid && !document.hidden) report("WINDOW_BLUR");
    }, 0);
  });
  function handleClipboard() {
    if (currentMode === "strict_exam") report("CLIPBOARD_EVENT");
  }
  document.addEventListener("copy", handleClipboard);
  document.addEventListener("paste", handleClipboard);
  document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement && currentMode === "strict_exam") report("FULLSCREEN_EXIT");
  });

  update();
  setInterval(update, 2000);
})();
