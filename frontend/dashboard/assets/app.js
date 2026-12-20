const $ = id => document.getElementById(id);
const TOKEN_KEY = "jmy_ras_session_token";
const OWNER_TOKEN_KEY = "jmy_ras_owner_session_token";
const QUEUE_KEY = "jmy_ras_offline_queue";
let deferredInstallPrompt = null;

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let message = "HTTP " + response.status;
    try { message = (await response.json()).detail || message; } catch {}
    throw new Error(message);
  }
  return response.json();
}


const PAGE_META = {
 overview:["Control Center","System overview and shortcuts to each feature."],
 devices:["This device","Manage this browser’s paired-device session."],
 pairing:["Device pairing","Enroll a trusted device using a one-time code."],
 "host-agent":["Host Agent","Authenticated host health and read-only inventory."],
 owner:["Owner console","Owner-only device administration and forensic evidence."],
 evidence:["Evidence collection","Owner-only forensic evidence intake, integrity verification, and custody records."],
 offline:["Offline notes","Create and synchronize local operational notes."],
 audit:["Security & audit","Review transport security and system safeguards."]
};
function showPage(page,updateHistory=false){
 if(!Object.prototype.hasOwnProperty.call(PAGE_META,page)) page="overview";
 document.querySelectorAll("[data-page]").forEach(section=>{section.hidden=section.dataset.page!==page;});
 document.querySelectorAll("[data-feature-group]").forEach(group=>{group.hidden=!group.querySelector("[data-page]:not([hidden])");});
 document.querySelectorAll("[data-nav]").forEach(link=>{
  const active=link.dataset.nav===page;link.classList.toggle("active",active);
  if(active)link.setAttribute("aria-current","page");else link.removeAttribute("aria-current");
 });
 $("pageTitle").textContent=PAGE_META[page][0];$("pageDescription").textContent=PAGE_META[page][1];
 document.title=PAGE_META[page][0]+" | JMY-RAS";
 if(updateHistory&&location.hash!=="#"+page)history.pushState(null,"","#"+page);
 window.scrollTo({top:0,behavior:"auto"});
}
document.querySelectorAll("[data-nav],.feature-card").forEach(link=>{
 link.addEventListener("click",event=>{
  const page=link.getAttribute("href").slice(1);
  if(!Object.prototype.hasOwnProperty.call(PAGE_META,page))return;
  event.preventDefault();showPage(page,true);
 });
});
window.addEventListener("hashchange",()=>showPage(location.hash.slice(1)));
window.addEventListener("popstate",()=>showPage(location.hash.slice(1)));
window.addEventListener("beforeinstallprompt",event=>{
 event.preventDefault();deferredInstallPrompt=event;$("installAppButton").textContent="↓ Install JMY-RAS";
});
window.addEventListener("appinstalled",()=>{
 deferredInstallPrompt=null;$("installAppButton").textContent="✓ App installed";$("installAppButton").disabled=true;
});
$("installAppButton").addEventListener("click",async()=>{
 if(!deferredInstallPrompt){$("installAppButton").textContent="Browser menu → Add to Home screen";return;}
 deferredInstallPrompt.prompt();const choice=await deferredInstallPrompt.userChoice;
 if(choice&&choice.outcome==="accepted")$("installAppButton").textContent="Installing…";
 deferredInstallPrompt=null;
});

function setToken(token) {
  $("token").value = token || "";
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
}

function getQueue() {
  try {
    const value = JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]");
    return Array.isArray(value) ? value : [];
  } catch { return []; }
}

function saveQueue(queue) {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
  renderQueue();
}

function renderQueue() {
  const queue = getQueue();
  $("queueCount").textContent = queue.length + (queue.length === 1 ? " note waiting to sync" : " notes waiting to sync");
  const list = $("offlineNotes");
  list.textContent = "";
  if (!queue.length) {
    list.textContent = "No pending local notes. Previously synced notes are available in the server audit records.";
    return;
  }
  queue.slice().reverse().forEach(item => {
    const row = document.createElement("div");
    row.className = "device";
    const detail = document.createElement("div");
    const note = document.createElement("strong");
    const time = document.createElement("small");
    note.textContent = item.note;
    time.textContent = new Date(item.client_created_at).toLocaleString() + " · Pending";
    detail.append(note, time);
    row.append(detail);
    list.append(row);
  });
}

function setConnectionLabel() {
  $("connectionState").textContent = navigator.onLine ? "Network available" : "Offline";
}

function updateTransportSecurityStatus() {
  // This reports only the browser-to-dashboard/API connection. It does not
  // assert encryption for the separate host-agent or VPN connection.
  const https = location.protocol === "https:";
  $("transportSecurityTitle").textContent = https
    ? "Dashboard/API transport encrypted (HTTPS)"
    : "Dashboard/API transport is not encrypted";
  $("transportSecurityDetail").textContent = https
    ? "This browser connection uses HTTPS. Verify private-network encryption separately for host-agent traffic."
    : "This connection uses HTTP. Do not send pairing codes, bearer tokens, passwords, or evidence over this network.";
  $("transportSecurityIcon").textContent = https ? "✓" : "!";
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes, unit = 0;
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++; }
  return value.toFixed(unit === 0 ? 0 : 1) + " " + units[unit];
}

function setHostAgentStatus(label, state = "warning") {
  const status = $("hostAgentStatus");
  status.textContent = label;
  status.className = "tag " + state;
}

function clearHostAgentDetails() {
  ["agentHostname", "agentOs", "agentKernel", "agentArchitecture",
   "agentCpu", "agentMemory", "agentVersion"].forEach(id => { $(id).textContent = "—"; });
  $("hostAgentCapabilities").textContent = "Waiting for authenticated host data.";
  $("hostAgentSecurity").textContent = "Security details will appear after authentication.";
}

let hostAgentRefreshInFlight = false;

async function refreshHostAgent() {
  if (hostAgentRefreshInFlight) return;
  const button = $("refreshHostAgent");
  const token = $("token").value.trim();
  if (!token) {
    setHostAgentStatus("Authentication required");
    $("hostAgentMessage").textContent = "Enter a paired device bearer token in This device, then select “Use token”.";
    clearHostAgentDetails();
    return;
  }

  hostAgentRefreshInFlight = true;
  button.disabled = true;
  button.textContent = "Loading…";
  $("hostAgentMessage").textContent = "Requesting authenticated health and inventory from the host agent…";
  const checkStartedAt = performance.now();
  const checkedAt = () => new Date().toLocaleTimeString();
  try {
    const headers = { Authorization: "Bearer " + token };
    const [health, host] = await Promise.all([
      api("/api/host-agent/health", { headers }),
      api("/api/host-agent/host", { headers })
    ]);

    $("agentHostname").textContent = host.hostname || "Unknown";
    $("agentOs").textContent = host.distribution || host.operating_system || "Unknown";
    $("agentKernel").textContent = host.kernel || "Unknown";
    $("agentArchitecture").textContent = host.architecture || "Unknown";
    $("agentCpu").textContent = Number.isFinite(host.cpu_usage_percent) ? host.cpu_usage_percent.toFixed(1) + "%" : "—";
    $("agentMemory").textContent = Number.isFinite(host.memory_used_percent)
      ? host.memory_used_percent.toFixed(1) + "% · " + formatBytes(host.memory_total_bytes)
      : "—";
    $("agentVersion").textContent = host.agent_version || health.agent_version || "Unknown";

    const capabilities = host.capabilities || {};
    const capabilityNames = {
      host_inventory: "Host inventory",
      screen_view: "Screen viewing",
      keyboard_mouse_control: "Keyboard and mouse control",
      terminal: "Remote terminal",
      file_transfer: "File transfer"
    };
    const capabilityList = $("hostAgentCapabilities");
    capabilityList.textContent = "";
    Object.entries(capabilityNames).forEach(([key, label]) => {
      const item = document.createElement("span");
      item.className = "capability " + (capabilities[key] ? "enabled" : "disabled");
      item.textContent = (capabilities[key] ? "✓ " : "— ") + label;
      capabilityList.append(item);
    });

    const security = host.security || {};
    $("hostAgentSecurity").textContent =
      "Authentication: " + (security.authentication || "not reported") +
      " · Transport: " + (security.transport || "not reported") +
      " · Remote command execution: " + (security.remote_command_execution ? "enabled" : "disabled");
    setHostAgentStatus(health.status === "healthy" ? "Connected" : "Degraded",
      health.status === "healthy" ? "" : "warning");
    const responseTimeMs = Math.round(performance.now() - checkStartedAt);
    $("hostAgentMessage").textContent =
      "Host inventory updated · Last checked " + checkedAt() +
      " · Response time " + responseTimeMs + " ms.";
  } catch (error) {
    const invalidToken = error.message === "Invalid access token" || error.message === "Bearer token required";
    setHostAgentStatus(invalidToken ? "Authentication failed" : "Agent unavailable");
    const responseTimeMs = Math.round(performance.now() - checkStartedAt);
    $("hostAgentMessage").textContent =
      "Check failed · Last checked " + checkedAt() +
      " · " + responseTimeMs + " ms · " + error.message;
    clearHostAgentDetails();
  } finally {
    button.disabled = false;
    button.textContent = "↻ Refresh";
    hostAgentRefreshInFlight = false;
  }
}

async function refresh() {
  try {
    await api("/api/health");
    $("health").textContent = "Healthy";
    $("statusText").textContent = "API online";
    const token = sessionStorage.getItem(TOKEN_KEY);
    if (!token) {
      $("os").textContent = "Pair a device to view";
      $("host").textContent = "Authentication required";
      $("cpu").textContent = "—";
      $("memory").textContent = "—";
      $("cpuBar").style.width = "0%";
      $("memBar").style.width = "0%";
    } else {
      try {
        const system = await api("/api/system/info", {
          headers: { Authorization: "Bearer " + token }
        });
        $("os").textContent = system.operating_system + " " + system.architecture;
        $("host").textContent = system.hostname + " · " + system.os_release;
        $("cpu").textContent = system.cpu_usage_percent + "%";
        $("cpuBar").style.width = Math.min(100, system.cpu_usage_percent) + "%";
        $("memory").textContent = system.memory.used_percent + "%";
        $("memBar").style.width = system.memory.used_percent + "%";
      } catch (error) {
        $("os").textContent = "Unavailable";
        $("host").textContent = error.message;
        $("cpu").textContent = "—";
        $("memory").textContent = "—";
        $("cpuBar").style.width = "0%";
        $("memBar").style.width = "0%";
      }
    }
  } catch (error) {
    $("health").textContent = "Offline";
    $("statusText").textContent = "API unavailable";
  }
  setConnectionLabel();
}

$("generateCode").onclick = async () => {
  const button = $("generateCode");
  button.disabled = true;
  button.textContent = "Generating…";
  try {
    const ownerToken = sessionStorage.getItem(OWNER_TOKEN_KEY);
    const result = ownerToken
      ? await ownerRequest("/api/owner/pairing/code", { method: "POST" })
      : await api("/api/pairing/code", { method: "POST" });
    $("pairCode").textContent = result.pairing_code;
    $("expiry").textContent = "Expires in " + result.expires_in_seconds + " seconds. Keep it private.";
    $("codeBox").classList.remove("hidden");
  } catch (error) {
    alert("On a hosted dashboard, sign in as owner before generating a pairing code. On a local dashboard, generate it from the host computer. " + error.message);
  } finally {
    button.disabled = false;
    button.textContent = "＋ Generate pairing code";
  }
};

$("claimForm").addEventListener("submit", async event => {
  event.preventDefault();
  const button = $("claimButton");
  const output = $("claimResult");
  button.disabled = true;
  button.textContent = "Pairing…";
  output.classList.add("hidden");
  try {
    const result = await api("/api/pairing/claim", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        code: $("claimCode").value.trim(),
        device_name: $("deviceName").value.trim(),
        platform: "Android"
      })
    });
    setToken(result.access_token);
    $("claimCode").value = "";
    output.textContent = "Phone paired successfully. Your token is saved for this browser tab session. Keep it private.";
    output.classList.remove("hidden");
    await devices();
    await refreshHostAgent();
    await syncQueue();
  } catch (error) {
    output.textContent = "Pairing failed: " + error.message;
    output.classList.remove("hidden");
  } finally {
    button.disabled = false;
    button.textContent = "Pair this phone";
  }
});

async function devices() {
  const token = $("token").value.trim();
  if (!token) {
    $("deviceList").textContent = "Enter a paired device bearer token to view this device.";
    return;
  }
  try {
    const result = await api("/api/devices", {
      headers: { Authorization: "Bearer " + token }
    });
    $("deviceList").textContent = "";
    if (!result.devices.length) {
      $("deviceList").textContent = "No active device record was returned.";
      return;
    }
    result.devices.forEach(device => {
      const row = document.createElement("div");
      row.className = "device";
      const details = document.createElement("div");
      const name = document.createElement("strong");
      const meta = document.createElement("small");
      name.textContent = device.name;
      meta.textContent = device.platform + " · " + device.created_at;
      details.append(name, meta);
      const tag = document.createElement("span");
      tag.className = "tag";
      tag.textContent = "THIS DEVICE";
      row.append(details, tag);
      $("deviceList").append(row);
    });
  } catch (error) {
    $("deviceList").textContent = "Could not load devices: " + error.message;
    if (error.message === "Invalid access token") setToken("");
  }
}

async function ownerRequest(path, options = {}) {
  const token = sessionStorage.getItem(OWNER_TOKEN_KEY);
  if (!token) throw new Error("Owner sign in required");
  const headers = {
    ...(options.headers || {}),
    Authorization: "Bearer " + token
  };
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    let message = "HTTP " + response.status;
    try { message = (await response.json()).detail || message; } catch {}
    if (response.status === 401) clearOwnerSession();
    throw new Error(message);
  }
  return response.json();
}

function setOwnerStatus(label, state = "warning") {
  const status = $("ownerStatus");
  status.textContent = label;
  status.className = "tag " + state;
}

function clearOwnerSession(message = "Owner session ended. Sign in to manage devices.") {
  sessionStorage.removeItem(OWNER_TOKEN_KEY);
  $("ownerAdminControls").classList.add("hidden");
  $("evidenceAdminControls").classList.add("hidden");
  setOwnerStatus("Not signed in");
  $("ownerMessage").textContent = message;
}

async function loadOwnerDevices() {
  const result = await ownerRequest("/api/owner/devices");
  const list = $("ownerDeviceList");
  list.textContent = "";
  if (!result.devices.length) {
    list.textContent = "No devices have been paired yet.";
    return;
  }

  result.devices.forEach(device => {
    const row = document.createElement("div");
    row.className = "device";
    const detail = document.createElement("div");
    const name = document.createElement("strong");
    const meta = document.createElement("small");
    name.textContent = device.name;
    meta.textContent = device.platform + " · " + device.created_at;
    detail.append(name, meta);
    const status = document.createElement("span");
    status.className = "tag " + (device.is_active ? "" : "warning");
    status.textContent = device.is_active ? "ACTIVE" : "REVOKED";
    row.append(detail, status);

    if (device.is_active) {
      const revoke = document.createElement("button");
      revoke.type = "button";
      revoke.className = "secondary";
      revoke.textContent = "Revoke";
      revoke.addEventListener("click", async () => {
        if (!window.confirm("Revoke access for " + device.name + "?")) return;
        revoke.disabled = true;
        try {
          await ownerRequest("/api/owner/devices/" + encodeURIComponent(device.id) + "/revoke", {
            method: "POST"
          });
          $("ownerMessage").textContent = "Access revoked for " + device.name + ".";
          await loadOwnerDevices();
          await loadOwnerAudit();
        } catch (error) {
          $("ownerMessage").textContent = "Could not revoke device: " + error.message;
          revoke.disabled = false;
        }
      });
      row.append(revoke);
    }
    list.append(row);
  });
}

async function loadOwnerAudit() {
  const result = await ownerRequest("/api/owner/audit/recent?limit=50");
  const list = $("ownerAuditList");
  list.textContent = "";
  if (!result.events.length) {
    list.textContent = "No audit events recorded yet.";
    return;
  }
  result.events.forEach(event => {
    const row = document.createElement("div");
    row.className = "device";
    const detail = document.createElement("div");
    const name = document.createElement("strong");
    const meta = document.createElement("small");
    name.textContent = event.event;
    meta.textContent = (event.device_id || "System") + " · " + event.timestamp + " · " + event.details;
    detail.append(name, meta);
    row.append(detail);
    list.append(row);
  });
}

async function loadOwnerEvidence() {
  const result = await ownerRequest("/api/owner/evidence?limit=100");
  const list = $("evidenceList");
  list.textContent = "";
  if (!result.evidence.length) {
    list.textContent = "No evidence has been collected yet.";
    return;
  }

  result.evidence.forEach(item => {
    const row = document.createElement("div");
    row.className = "device evidence-row";
    const detail = document.createElement("div");
    const name = document.createElement("strong");
    const meta = document.createElement("small");
    name.textContent = item.original_filename;
    meta.textContent = formatBytes(item.size_bytes) + " · SHA-256 " + item.sha256 +
      " · Collected " + new Date(item.collected_at).toLocaleString();
    detail.append(name, meta);
    row.append(detail);

    const verify = document.createElement("button");
    verify.type = "button";
    verify.className = "secondary";
    verify.textContent = "Verify";
    verify.addEventListener("click", async () => {
      verify.disabled = true;
      try {
        const result = await ownerRequest("/api/owner/evidence/" +
          encodeURIComponent(item.id) + "/verify", { method: "POST" });
        $("evidenceMessage").textContent = result.integrity_valid
          ? "Integrity verified: SHA-256 and file size match the collection record."
          : "INTEGRITY WARNING: the stored file does not match its original SHA-256 or size.";
      } catch (error) {
        $("evidenceMessage").textContent = "Verification failed: " + error.message;
      } finally {
        verify.disabled = false;
      }
    });

    const verifyChain = document.createElement("button");
    verifyChain.type = "button";
    verifyChain.className = "secondary";
    verifyChain.textContent = "Verify custody";
    verifyChain.addEventListener("click", async () => {
      verifyChain.disabled = true;
      try {
        const result = await ownerRequest("/api/owner/evidence/" +
          encodeURIComponent(item.id) + "/verify-custody", { method: "POST" });
        $("evidenceMessage").textContent = result.chain_valid
          ? "Custody chain verified: " + result.event_count + " event(s) are linked and valid."
          : "CUSTODY WARNING: hash-chain validation failed at event " + result.first_invalid_event_id + ".";
        await loadOwnerAudit();
      } catch (error) {
        $("evidenceMessage").textContent = "Custody verification failed: " + error.message;
      } finally {
        verifyChain.disabled = false;
      }
    });

    const download = document.createElement("button");
    download.type = "button";
    download.className = "secondary";
    download.textContent = "Download";
    download.addEventListener("click", async () => {
      download.disabled = true;
      try {
        const token = sessionStorage.getItem(OWNER_TOKEN_KEY);
        const response = await fetch("/api/owner/evidence/" +
          encodeURIComponent(item.id) + "/download", {
            headers: { Authorization: "Bearer " + token }
          });
        if (!response.ok) {
          let message = "HTTP " + response.status;
          try { message = (await response.json()).detail || message; } catch {}
          throw new Error(message);
        }
        const objectUrl = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = objectUrl;
        link.download = item.original_filename;
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
        $("evidenceMessage").textContent = "Evidence download started. The download action was recorded in custody history.";
      } catch (error) {
        $("evidenceMessage").textContent = "Download failed: " + error.message;
      } finally {
        download.disabled = false;
      }
    });

    const note = document.createElement("button");
    note.type = "button";
    note.className = "secondary";
    note.textContent = "Custody note";
    note.addEventListener("click", async () => {
      const value = window.prompt("Enter a custody note (maximum 500 characters):");
      if (!value || !value.trim()) return;
      try {
        await ownerRequest("/api/owner/evidence/" +
          encodeURIComponent(item.id) + "/custody-note", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ note: value.trim().slice(0, 500) })
          });
        $("evidenceMessage").textContent = "Custody note recorded.";
      } catch (error) {
        $("evidenceMessage").textContent = "Could not record custody note: " + error.message;
      }
    });

    row.append(verify, verifyChain, download, note);
    list.append(row);
  });
}

async function refreshOwnerDashboard() {
  try {
    await ownerRequest("/api/owner/me");
    $("ownerAdminControls").classList.remove("hidden");
    $("evidenceAdminControls").classList.remove("hidden");
    setOwnerStatus("Owner authenticated", "");
    await loadOwnerDevices();
    await loadOwnerAudit();
    await loadOwnerEvidence();
    $("ownerMessage").textContent = "Owner session active. Device administration and forensic evidence management are enabled.";
  } catch (error) {
    $("ownerMessage").textContent = "Owner session unavailable: " + error.message;
  }
}

$("ownerLoginForm").addEventListener("submit", async event => {
  event.preventDefault();
  const button = $("ownerLoginButton");
  button.disabled = true;
  button.textContent = "Signing in…";
  try {
    const result = await api("/api/owner/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: $("ownerPassword").value })
    });
    sessionStorage.setItem(OWNER_TOKEN_KEY, result.access_token);
    $("ownerPassword").value = "";
    $("ownerAdminControls").classList.remove("hidden");
    setOwnerStatus("Owner authenticated", "");
    await refreshOwnerDashboard();
  } catch (error) {
    $("ownerMessage").textContent = "Owner sign in failed: " + error.message;
  } finally {
    button.disabled = false;
    button.textContent = "Owner sign in";
  }
});

$("ownerLogout").onclick = async () => {
  try {
    await ownerRequest("/api/owner/logout", { method: "POST" });
  } catch (error) {
    $("ownerMessage").textContent = "Owner sign out: " + error.message;
  } finally {
    clearOwnerSession("Signed out. The owner session token was removed from this tab.");
  }
};
$("ownerRefresh").onclick = refreshOwnerDashboard;

$("acquireSystemMetadata").addEventListener("click", async () => {
  const button = $("acquireSystemMetadata");
  button.disabled = true;
  button.textContent = "Acquiring metadata…";
  $("acquisitionMessage").textContent = "Collecting the documented read-only system metadata allowlist and registering its SHA-256 evidence manifest…";
  try {
    const result = await ownerRequest("/api/owner/acquisition/system", { method: "POST" });
    $("acquisitionMessage").textContent =
      "Acquisition saved. Evidence ID: " + result.evidence_id +
      " · SHA-256: " + result.sha256 +
      " · " + result.size_bytes + " bytes. Scope: system metadata only.";
    await loadOwnerEvidence();
    await loadOwnerAudit();
  } catch (error) {
    $("acquisitionMessage").textContent = "Metadata acquisition failed: " + error.message;
  } finally {
    button.disabled = false;
    button.textContent = "Acquire system metadata";
  }
});

$("evidenceUploadForm").addEventListener("submit", async event => {
  event.preventDefault();
  const file = $("evidenceFile").files[0];
  if (!file) return;
  const button = $("evidenceUploadButton");
  if (file.size === 0) {
    $("evidenceMessage").textContent = "Empty evidence files are not accepted.";
    return;
  }
  if (file.size > 25 * 1024 * 1024) {
    $("evidenceMessage").textContent = "The selected file exceeds the 25 MiB upload limit.";
    return;
  }
  button.disabled = true;
  button.textContent = "Uploading and hashing…";
  $("evidenceMessage").textContent = "Uploading evidence. Keep this page open until the upload finishes.";
  try {
    const token = sessionStorage.getItem(OWNER_TOKEN_KEY);
    const response = await fetch("/api/owner/evidence", {
      method: "POST",
      headers: {
        Authorization: "Bearer " + token,
        "X-Evidence-Filename": encodeURIComponent(file.name),
        "Content-Type": file.type || "application/octet-stream"
      },
      body: file
    });
    if (!response.ok) {
      let message = "HTTP " + response.status;
      try { message = (await response.json()).detail || message; } catch {}
      if (response.status === 401) clearOwnerSession();
      throw new Error(message);
    }
    const result = await response.json();
    $("evidenceFile").value = "";
    $("evidenceMessage").textContent = "Evidence stored. SHA-256: " + result.sha256;
    await loadOwnerEvidence();
    await loadOwnerAudit();
  } catch (error) {
    $("evidenceMessage").textContent = "Evidence upload failed: " + error.message;
  } finally {
    button.disabled = false;
    button.textContent = "Upload and calculate SHA-256";
  }
});

async function syncQueue() {
  const queue = getQueue();
  const token = $("token").value.trim();
  if (!queue.length) {
    $("syncMessage").textContent = "No notes are waiting to sync.";
    renderQueue();
    return;
  }
  if (!navigator.onLine) {
    $("syncMessage").textContent = "Offline: notes remain safely queued on this browser.";
    return;
  }
  if (!token) {
    $("syncMessage").textContent = "Notes are saved locally. Pair this device or enter its access token to sync.";
    return;
  }
  try {
    const result = await api("/api/sync/events", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
      body: JSON.stringify({ events: queue })
    });
    const sentIds = new Set(queue.map(item => item.event_id));
    saveQueue(getQueue().filter(item => !sentIds.has(item.event_id)));
    $("syncMessage").textContent = result.accepted + " note(s) synced; " + result.duplicates + " duplicate(s) safely ignored.";
  } catch (error) {
    $("syncMessage").textContent = "Sync postponed: " + error.message + ". Notes remain on this browser.";
  }
}

$("offlineNoteForm").addEventListener("submit", event => {
  event.preventDefault();
  const note = $("offlineNote").value.trim();
  if (!note) return;
  const queue = getQueue();
  queue.push({
    event_id: crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + "-" + Math.random().toString(36).slice(2),
    event_type: "operator_note",
    note,
    client_created_at: new Date().toISOString()
  });
  try {
    saveQueue(queue);
    $("offlineNote").value = "";
    $("syncMessage").textContent = "Note saved on this device. It will sync when the host is reachable.";
    syncQueue();
  } catch {
    $("syncMessage").textContent = "Browser storage is unavailable or full. Export your note before leaving this page.";
  }
});

$("saveToken").onclick = () => {
  const token = $("token").value.trim();
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  devices();
  refreshHostAgent();
  syncQueue();
};
$("clearToken").onclick = () => {
  setToken("");
  $("deviceList").textContent = "Token cleared from this browser tab session.";
  setHostAgentStatus("Authentication required");
  $("hostAgentMessage").textContent = "Enter a paired device bearer token to load host information.";
  clearHostAgentDetails();
};
$("refreshDevices").onclick = devices;
$("refreshHostAgent").onclick = refreshHostAgent;
$("syncNow").onclick = syncQueue;
window.addEventListener("online", () => { setConnectionLabel(); refresh(); syncQueue(); });
window.addEventListener("offline", setConnectionLabel);

const savedOwnerToken = sessionStorage.getItem(OWNER_TOKEN_KEY);
if (savedOwnerToken) refreshOwnerDashboard();

const savedToken = sessionStorage.getItem(TOKEN_KEY);
if (savedToken) $("token").value = savedToken;
renderQueue();
setConnectionLabel();
updateTransportSecurityStatus();
showPage(location.hash.slice(1)||"overview");
refresh();
if (savedToken) {
  devices();
  refreshHostAgent();
  syncQueue();
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  refresh();
  if ($("token").value.trim()) refreshHostAgent();
  syncQueue();
});

setInterval(() => {
  if (document.visibilityState !== "visible") return;
  refresh();
  if ($("token").value.trim()) refreshHostAgent();
  syncQueue();
}, 30000);

if ("serviceWorker" in navigator &&
    (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/dashboard/sw.js", { scope: "/dashboard/" })
      .catch(error => console.warn("PWA service worker:", error));
  });
}
