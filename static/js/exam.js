const QUESTIONS = [
  { q: "What is the time complexity of binary search on a sorted array?", o: ["O(n)", "O(log n)", "O(n²)", "O(1)"] },
  { q: "Which data structure uses FIFO ordering?", o: ["Stack", "Queue", "Binary tree", "Hash table"] },
  { q: "Which traversal of a BST yields sorted output?", o: ["Pre-order", "Post-order", "In-order", "Level-order"] },
  { q: "Worst-case time complexity of quicksort?", o: ["O(n log n)", "O(n)", "O(n²)", "O(log n)"] },
  { q: "Which structure is typically used for BFS?", o: ["Stack", "Queue", "Heap", "Array of arrays"] },
];
const answers = {};
let cur = 0;
const $ = id => document.getElementById(id);

function show() {
  $("qnum").textContent = cur + 1;
  $("qtotal").textContent = QUESTIONS.length;
  $("qtext").textContent = QUESTIONS[cur].q;
  $("options").innerHTML = "";
  QUESTIONS[cur].o.forEach((text, i) => {
    const label = document.createElement("label");
    label.className = "opt";
    const input = document.createElement("input");
    input.type = "radio"; input.name = "ans"; input.checked = answers[cur] === i;
    input.onchange = () => { answers[cur] = i; };
    label.append(input, text);
    $("options").append(label);
  });
  $("prev").disabled = cur === 0;
  $("next").disabled = cur === QUESTIONS.length - 1;
}
$("prev").onclick = () => { cur--; show(); };
$("next").onclick = () => { cur++; show(); };
$("submit").onclick = () => {
  const n = Object.keys(answers).length;
  if (confirm(`Submit exam? You answered ${n} of ${QUESTIONS.length} questions.`)) alert("Exam submitted (demo only).");
};

let remaining = 45 * 60;
setInterval(() => {
  remaining = Math.max(0, remaining - 1);
  $("timer").textContent = `${String(Math.floor(remaining / 60)).padStart(2, "0")}:${String(remaining % 60).padStart(2, "0")}`;
}, 1000);

function render(s) {
  $("p-state").textContent = s.session_active ? "ACTIVE" : "Not started";
  $("p-face").textContent = s.face_visible === null ? "-" : s.face_visible ? "Visible" : "Not visible";
  $("p-person").textContent = s.person_count ?? "-";
  $("p-phone").textContent = s.phone_detected === null ? "-" : s.phone_detected ? "Detected" : "Not detected";
}
function connect() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = m => render(JSON.parse(m.data).status);
  ws.onclose = () => setTimeout(connect, 2000);
}
show();
connect();
