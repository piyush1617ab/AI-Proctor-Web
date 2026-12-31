const API = "http://127.0.0.1:8000";
const $ = (id) => document.getElementById(id);
let active = false;
let pending = false;
let busy = false;
let revision = 0;
$("toggle").disabled = true;

function updateScoreBadge(score) {
  const el = $("scoreBadge");
  if (score === null || score === undefined) {
    el.textContent = "--/100";
    el.className = "score-pill";
    return;
  }
  el.textContent = `${score}/100`;
  el.className = "score-pill " + (score >= 80 ? "good" : score >= 50 ? "warn" : "bad");
}

async function loadPrefs() {
  const prefs = await chrome.storage.local.get({
    mode: "interview",
    showOverlay: true
  });
  $("modeSelect").value = prefs.mode;
  $("overlayToggle").checked = prefs.showOverlay;
}

async function refresh() {
  if (busy) return;
  const request = ++revision;
  try {
    const res = await fetch(`${API}/api/status`);
    if (!res.ok) throw new Error("Status unavailable");
    const s = await res.json();
    if (request !== revision) return;
    pending = Boolean(s.shutdown_pending);
    active = Boolean(s.session_active);
    $("backend").textContent = "● Connected";
    $("backend").className = "status-ok";
    $("sid").textContent = s.session_id || "-";
    $("state").textContent = s.monitoring_failed ? "Monitoring failed"
      : pending ? "Shutdown pending" : active ? `ACTIVE (${s.mode || "interview"})` : "Stopped";
    $("face").textContent = s.face_visible === null ? "-" : s.face_visible ? "✓ Visible" : "✗ Not visible";
    $("person").textContent = s.person_count ?? "-";
    $("phone").textContent = s.phone_detected === null ? "-" : s.phone_detected ? "Detected" : "None";
    $("warn").textContent = s.risk_event_count ?? 0;
    $("msg").textContent = s.error || "";
    updateScoreBadge(s.trust_score);

    const btn = $("toggle");
    btn.textContent = pending ? "Retry Stop" : active ? "Stop Proctoring" : "Start Proctoring";
    btn.className = active || pending ? "btn-danger" : "btn-primary";
    btn.disabled = false;
    $("candidateName").disabled = active || pending;
    $("modeSelect").disabled = active || pending;
  } catch {
    if (request !== revision) return;
    $("backend").textContent = "○ Not reachable";
    $("backend").className = "status-bad";
    $("msg").textContent = "Start backend: uvicorn app:app --reload";
    $("toggle").disabled = true;
    updateScoreBadge(null);
  }
}

$("toggle").onclick = async () => {
  if (busy) return;
  busy = true;
  ++revision;
  $("toggle").disabled = true;
  const stopping = active || pending;
  try {
    const url = `${API}/api/session/${stopping ? "stop" : "start"}`;
    const opts = stopping
      ? { method: "POST" }
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            candidate_name: $("candidateName").value.trim() || "Candidate",
            mode: $("modeSelect").value
          })
        };
    const r = await fetch(url, opts);
    if (!r.ok) $("msg").textContent = (await r.json()).detail || "Request failed";
    await chrome.runtime.sendMessage({ type: "SYNC_NOW" });
  } catch {
    $("msg").textContent = "Backend unavailable";
  }
  busy = false;
  await refresh();
};

$("openPanel").onclick = async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab?.windowId) {
    await chrome.sidePanel.open({ windowId: tab.windowId });
    window.close();
  }
};

$("openDash").onclick = async () => {
  await chrome.tabs.create({ url: `${API}/dashboard` });
};

$("modeSelect").onchange = async () => {
  await chrome.storage.local.set({ mode: $("modeSelect").value });
};

$("overlayToggle").onchange = async () => {
  await chrome.storage.local.set({ showOverlay: $("overlayToggle").checked });
};

(async () => {
  await loadPrefs();
  await refresh();
  setInterval(refresh, 1000);
})();
