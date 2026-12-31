// Real content script with synthetic DOM events and a manually advanced timer queue.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const test = require("node:test");
const source = fs.readFileSync(path.join(__dirname, "../extension/content.js"), "utf8");

async function page() {
  const listeners = {};
  const signals = [];
  const timers = new Set();
  let sid = "PROCTOR-001";
  let poll;
  const addEventListener = (name, handler) => { listeners[name] = handler; };
  const document = {
    hidden: false, addEventListener, body: { appendChild() {} },
    createElement: () => ({ style: {} })
  };
  vm.runInNewContext(source, {
    document, window: { addEventListener },
    setInterval: fn => { poll = fn; },
    setTimeout: fn => { timers.add(fn); return fn; },
    clearTimeout: fn => timers.delete(fn),
    chrome: { runtime: { sendMessage(message) {
      if (message.type === "GET_STATUS") return { status: { session_active: true, session_id: sid } };
      signals.push(message.eventType);
    } } }
  });
  await Promise.resolve();
  return {
    signals, blur: listeners.blur,
    hide() { document.hidden = true; listeners.visibilitychange(); },
    flush() { for (const fn of timers) fn(); timers.clear(); },
    switchSession() { sid = "PROCTOR-002"; return poll(); }
  };
}

for (const order of [["blur", "hide"], ["hide", "blur"]]) {
  test(order.join(" then ") + " emits one hidden signal", async () => {
    const demo = await page();
    for (const action of order) demo[action]();
    demo.flush();
    assert.deepEqual(demo.signals, ["TAB_SWITCH"]);
  });
}

test("visible blur survives and a later hide remains distinct", async () => {
  const demo = await page();
  demo.blur();
  demo.flush();
  demo.hide();
  assert.deepEqual(demo.signals, ["WINDOW_BLUR", "TAB_SWITCH"]);
});

test("pending blur cannot migrate to another session", async () => {
  const demo = await page();
  demo.blur();
  await demo.switchSession();
  demo.flush();
  assert.deepEqual(demo.signals, []);
});
