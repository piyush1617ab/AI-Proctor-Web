// Offline popup regression. The VM receives only fake browser and HTTP APIs.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const test = require("node:test");
const source = fs.readFileSync(path.join(__dirname, "../extension/popup.js"), "utf8");

for (const failed of [false, true]) {
  test(failed ? "failed worker cleanup" : "timed-out shutdown", async () => {
    const elements = {};
    const calls = [];
    let pending = true;
    const context = {
      document: { getElementById: id => elements[id] ??= { value: "" } },
      chrome: {
        storage: { local: { get: async defaults => defaults } },
        runtime: { sendMessage: async () => {} }
      },
      setInterval: () => {},
      fetch: async (url, options) => {
        if (options) {
          calls.push([url, options.method]);
          pending = calls.length < 2;
          return { ok: !pending, json: async () => ({ detail: "Retry stop" }) };
        }
        return { ok: true, json: async () => ({
          session_active: false, shutdown_pending: pending, monitoring_failed: pending && failed
        }) };
      }
    };
    await vm.runInNewContext(source, context);
    assert.equal(elements.state.textContent, failed ? "Monitoring failed" : "Shutdown pending");
    for (let attempt = 0; attempt < 2; attempt++) {
      assert.equal(elements.toggle.textContent, "Retry Stop");
      assert.equal(elements.toggle.disabled, false);
      assert.equal(elements.modeSelect.disabled, true);
      await elements.toggle.onclick();
      assert.deepEqual(calls[attempt], ["http://127.0.0.1:8000/api/session/stop", "POST"]);
    }
    assert.equal(elements.toggle.textContent, "Start Proctoring");
    assert.equal(elements.modeSelect.disabled, false);
  });
}
