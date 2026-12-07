const API = "http://127.0.0.1:8000";
const $ = id => document.getElementById(id);
let active = false;

async function refresh() {
  try {
    const s = await (await fetch(`${API}/api/status`)).json();
    active = s.session_active;
    $("backend").textContent = "● Connected";
    $("sid").textContent = s.session_id || "-";
    $("state").textContent = active ? "ACTIVE" : "Stopped";
    $("face").textContent = s.face_visible === null ? "-" : s.face_visible ? "✓ Visible" : "✗ Not visible";
    $("person").textContent = s.person_count ?? "-";
    $("phone").textContent = s.phone_detected === null ? "-" : s.phone_detected ? "Detected" : "None";
    $("warn").textContent = s.risk_event_count;
    $("msg").textContent = s.error || "";
    $("toggle").textContent = active ? "Stop Proctoring" : "Start Proctoring";
    $("toggle").disabled = false;
  } catch (e) {
    $("backend").textContent = "○ Not reachable";
    $("msg").textContent = "Start the backend: uvicorn app:app --reload";
    $("toggle").disabled = true;
  }
}

$("toggle").onclick = async () => {
  try {
    const r = await fetch(`${API}/api/session/${active ? "stop" : "start"}`, { method: "POST" });
    if (!r.ok) $("msg").textContent = (await r.json()).detail || "Request failed";
  } catch (e) { $("msg").textContent = "Backend unavailable"; }
  refresh();
};
refresh();
setInterval(refresh, 1000);
