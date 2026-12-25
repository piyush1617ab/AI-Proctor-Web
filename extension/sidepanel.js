const API = "http://127.0.0.1:8000";
const $ = (id) => document.getElementById(id);
let active = false;
let currentSid = null;
let renderedCount = 0;

function setScore(score, verdict) {
  const pill = $("spScore");
  if (score === null || score === undefined) {
    pill.textContent = "--/100";
    pill.className = "score-pill";
    $("spVerdict").textContent = "-";
    return;
  }
  pill.textContent = `${score}/100`;
  pill.className = "score-pill " + (score >= 80 ? "good" : score >= 50 ? "warn" : "bad");
  $("spVerdict").textContent = verdict || "-";
}

async function refresh() {
  try {
    const res = await fetch(`${API}/api/status`);
    const s = await res.json();
    active = Boolean(s.session_active);
    currentSid = s.session_id;
    $("spConn").textContent = active ? "● Live Proctoring Active" : "● Backend Connected";
    $("spSid").textContent = currentSid || "-";
    $("spPerson").textContent = s.person_count ?? "-";
    $("spFace").textContent = s.face_visible === null ? "-" : s.face_visible ? "Visible" : "Missing";
    $("spHead").textContent = s.head_direction || "-";
    $("spPhone").textContent = s.phone_detected === null ? "-" : s.phone_detected ? "DETECTED" : "None";
    $("spCount").textContent = s.risk_event_count ?? 0;
    $("spMsg").textContent = s.error || "";
    setScore(s.trust_score, s.verdict);

    const btn = $("spToggle");
    btn.textContent = active ? "Stop Session" : "Start Session";
    btn.className = active ? "btn-danger" : "btn-primary";
    btn.disabled = false;
    $("spExport").disabled = !currentSid;

    if (currentSid) {
      const evRes = await fetch(`${API}/api/events?session_id=${encodeURIComponent(currentSid)}`);
      const evs = await evRes.json();
      if (evs.length !== renderedCount) {
        renderedCount = evs.length;
        const list = $("spEvents");
        list.innerHTML = "";
        for (const ev of [...evs].reverse().slice(0, 30)) {
          const li = document.createElement("li");
          li.className = `ev-${ev.severity}`;
          li.textContent = `[${ev.timestamp.slice(11)}] ${ev.event_type} — ${ev.details}`;
          list.appendChild(li);
        }
      }
    }
  } catch {
    $("spConn").textContent = "○ Backend Offline";
    $("spMsg").textContent = "Run: uvicorn app:app --reload";
    $("spToggle").disabled = true;
    setScore(null, null);
  }
}

$("spToggle").onclick = async () => {
  try {
    const url = `${API}/api/session/${active ? "stop" : "start"}`;
    const opts = active
      ? { method: "POST" }
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            candidate_name: $("spCandidate").value.trim() || "Candidate",
            mode: $("spMode").value
          })
        };
    await fetch(url, opts);
    await chrome.runtime.sendMessage({ type: "SYNC_NOW" });
  } catch {
    $("spMsg").textContent = "Failed to reach backend";
  }
  await refresh();
};

$("spExport").onclick = async () => {
  if (!currentSid) return;
  await chrome.tabs.create({ url: `${API}/api/report/${encodeURIComponent(currentSid)}?format=markdown` });
};

refresh();
setInterval(refresh, 1000);
