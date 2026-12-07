// Injects a small read-only status panel into the mock exam page. No data leaves localhost.
(() => {
  const panel = document.createElement("div");
  panel.id = "ai-proctor-panel";
  document.body.appendChild(panel);
  async function update() {
    try {
      const s = await (await fetch("/api/status")).json();
      const face = s.face_visible === null ? "-" : s.face_visible ? "✓" : "✗";
      panel.textContent = s.session_active
        ? `Proctoring Active | Face ${face} | Person ${s.person_count} | Warnings ${s.risk_event_count}`
        : "Proctoring not started";
    } catch (e) { panel.textContent = "Proctor backend unreachable"; }
  }
  update();
  setInterval(update, 1000);
})();
