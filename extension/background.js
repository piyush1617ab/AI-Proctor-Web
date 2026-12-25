const DEFAULT_API = "http://127.0.0.1:8000";

async function getConfig() {
  const data = await chrome.storage.local.get({
    apiUrl: DEFAULT_API,
    sessionActive: false,
    mode: "interview",
    showOverlay: true,
    lastStatus: null
  });
  return data;
}

async function syncBackendStatus() {
  const cfg = await getConfig();
  try {
    const res = await fetch(`${cfg.apiUrl}/api/status`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const status = await res.json();
    const active = Boolean(status.session_active);
    const warnings = Number(status.risk_event_count || 0);

    await chrome.storage.local.set({
      sessionActive: active,
      mode: status.mode || cfg.mode,
      lastStatus: status,
      backendConnected: true
    });

    if (active) {
      await chrome.action.setBadgeText({ text: warnings > 0 ? String(warnings) : "ON" });
      await chrome.action.setBadgeBackgroundColor({
        color: warnings > 0 ? "#dc2626" : "#16a34a"
      });
    } else {
      await chrome.action.setBadgeText({ text: "" });
    }
    return status;
  } catch (err) {
    await chrome.storage.local.set({ backendConnected: false, sessionActive: false });
    await chrome.action.setBadgeText({ text: "OFF" });
    await chrome.action.setBadgeBackgroundColor({ color: "#64748b" });
    return null;
  }
}

async function reportBrowserEvent(eventType, details, url = "") {
  const cfg = await getConfig();
  if (!cfg.sessionActive) return { ok: false, logged: false };
  try {
    const res = await fetch(`${cfg.apiUrl}/api/browser-event`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        event_type: eventType,
        details,
        url,
        source: "chrome-extension"
      })
    });
    if (!res.ok) return { ok: false, logged: false };
    const result = await res.json();
    if (result.logged && result.event?.severity === "HIGH") {
      chrome.notifications.create({
        type: "basic",
        iconUrl: "icons/icon-128.png",
        title: `AI Proctor Alert: ${eventType}`,
        message: details
      });
    }
    await syncBackendStatus();
    return result;
  } catch {
    return { ok: false, logged: false };
  }
}

chrome.runtime.onInstalled.addListener(async () => {
  await chrome.alarms.create("proctor-poll", { periodInMinutes: 0.5 });
  chrome.contextMenus.create({
    id: "open-proctor-sidepanel",
    title: "Open AI Proctor Live Panel",
    contexts: ["all"]
  });
  await syncBackendStatus();
});

chrome.runtime.onStartup.addListener(async () => {
  await chrome.alarms.create("proctor-poll", { periodInMinutes: 0.5 });
  await syncBackendStatus();
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name === "proctor-poll") {
    await syncBackendStatus();
  }
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId === "open-proctor-sidepanel" && tab?.windowId) {
    await chrome.sidePanel.open({ windowId: tab.windowId });
  }
});

chrome.tabs.onActivated.addListener(async (activeInfo) => {
  const cfg = await getConfig();
  if (!cfg.sessionActive) return;
  try {
    const tab = await chrome.tabs.get(activeInfo.tabId);
    const title = tab?.title || "another tab";
    await reportBrowserEvent("TAB_SWITCH", `Switched active tab to "${title}"`, tab?.url || "");
  } catch {
    await reportBrowserEvent("TAB_SWITCH", "Switched active browser tab", "");
  }
});

chrome.windows.onFocusChanged.addListener(async (windowId) => {
  if (windowId !== chrome.windows.WINDOW_ID_NONE) return;
  const cfg = await getConfig();
  if (!cfg.sessionActive) return;
  await reportBrowserEvent("WINDOW_BLUR", "Browser window lost focus during active session", "");
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  (async () => {
    if (message?.type === "GET_STATUS") {
      const status = await syncBackendStatus();
      const cfg = await getConfig();
      sendResponse({ ok: Boolean(status), status, config: cfg });
      return;
    }
    if (message?.type === "BROWSER_EVENT") {
      const res = await reportBrowserEvent(
        message.eventType,
        message.details || "Browser activity detected",
        sender?.tab?.url || message.url || ""
      );
      sendResponse(res);
      return;
    }
    if (message?.type === "SYNC_NOW") {
      const status = await syncBackendStatus();
      sendResponse({ ok: Boolean(status), status });
      return;
    }
    sendResponse({ ok: false });
  })();
  return true;
});
