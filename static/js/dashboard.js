const $ = id => document.getElementById(id);
let startedAt = null;
let currentSessionId = null;

function setText(id, text, cls) { const el = $(id); el.textContent = text; el.className = cls || ""; }
const yn = (v, yes, no, yesCls) => v === null || v === undefined ? ["-", ""] : v ? [yes, yesCls] : [no, "ok"];

function addEvent(e, fresh) {
  const tr = document.createElement("tr");
  if (fresh) tr.className = "fresh";
  tr.insertCell().textContent = e.timestamp.slice(11);
  tr.insertCell().textContent = e.event_type;
  const badge = document.createElement("span");
  badge.className = "sev sev-" + e.severity;
  badge.textContent = e.severity;
  tr.insertCell().appendChild(badge);
  tr.insertCell().textContent = e.details;
  $("events").prepend(tr);
  $("latest").textContent = `${e.timestamp.slice(11)} ${e.event_type}`;
}

function render(s) {
  const active = s.session_active;
  currentSessionId = s.session_id || null;
  $("sid").textContent = currentSessionId || "-";
  $("state").textContent = active ? "Active" : "Inactive";
  $("dot").className = "dot " + (active ? "on" : "off");
  startedAt = active ? s.started_at : null;
  setText("person", s.person_count ?? "-", s.person_count > 1 || s.person_count === 0 ? "bad" : "");
  let [t, c] = yn(s.face_visible === null ? null : !s.face_visible, "Not visible", "Visible", "warn");
  setText("face", t, c);
  [t, c] = yn(s.phone_detected, "Detected", "Not detected", "bad"); setText("phone", t, c);
  [t, c] = yn(s.book_detected, "Detected", "Not detected", "warn"); setText("book", t, c);
  setText("dir", s.head_direction || "-", s.head_direction && s.head_direction !== "FORWARD" ? "warn" : "");
  [t, c] = yn(s.possible_talking, "Yes", "No", "warn"); setText("talk", t, c);
  $("fps").textContent = active ? s.fps : "-";
  $("count").textContent = s.risk_event_count;
  $("modeVal").textContent = s.mode || "-";

  const score = s.trust_score;
  const badge = $("trustBadge");
  if (score !== undefined && score !== null) {
    const cls = score >= 80 ? "good" : score >= 50 ? "warn" : "bad";
    badge.textContent = `Trust: ${score}/100`;
    badge.className = `trust-badge ${cls}`;
    setText("trustScore", `${score}/100`, score >= 80 ? "ok" : score >= 50 ? "warn" : "bad");
    setText("verdict", s.verdict || "-", score >= 80 ? "ok" : score >= 50 ? "warn" : "bad");
  }
  const err = $("error");
  err.hidden = !s.error;
  if (s.error) err.textContent = s.error;
}

setInterval(() => {
  if (!startedAt) return;
  const sec = Math.max(0, Math.floor(Date.now() / 1000 - startedAt));
  $("dur").textContent = [sec / 3600, (sec / 60) % 60, sec % 60].map(v => String(Math.floor(v)).padStart(2, "0")).join(":");
}, 1000);

function showError(msg) { const el = $("error"); el.hidden = false; el.textContent = msg; }

async function post(url, body = null) {
  try {
    const opts = { method: "POST" };
    if (body) {
      opts.headers = { "Content-Type": "application/json" };
      opts.body = JSON.stringify(body);
    }
    const r = await fetch(url, opts);
    const d = await r.json();
    if (!r.ok) showError(d.detail || "Request failed");
  } catch (e) { showError("Backend unavailable"); }
}
$("startBtn").onclick = () => post("/api/session/start", {
  candidate_name: $("candidateInput").value.trim() || "Candidate",
  mode: $("modeSelect").value
});
$("stopBtn").onclick = () => post("/api/session/stop");
$("exportCsvBtn").onclick = () => {
  if (!currentSessionId) return showError("No session available to export");
  window.open(`/api/report/${encodeURIComponent(currentSessionId)}?format=csv`, "_blank");
};
$("exportMdBtn").onclick = () => {
  if (!currentSessionId) return showError("No session available to export");
  window.open(`/api/report/${encodeURIComponent(currentSessionId)}?format=markdown`, "_blank");
};

function connect() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = () => { $("conn").textContent = "connected"; $("conn").className = "ok"; };
  ws.onclose = () => { $("conn").textContent = "disconnected - retrying"; $("conn").className = "bad"; setTimeout(connect, 2000); };
  ws.onmessage = m => { const d = JSON.parse(m.data); render(d.status); d.new_events.forEach(e => addEvent(e, true)); };
}

fetch("/api/events").then(r => r.json()).then(list => list.forEach(e => addEvent(e, false))).catch(() => showError("Could not load events"));
connect();
