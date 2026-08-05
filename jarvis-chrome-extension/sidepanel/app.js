/**
 * J.A.R.V.I.S. Side Panel — Application Logic
 * Handles UI interactions, message rendering, and agent orchestration.
 */

// ── DOM References ────────────────────────────────────────────
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);

const onboardingScreen = $("#onboarding-screen");
const mainScreen = $("#main-screen");
const apiKeyInput = $("#api-key-input");
const saveKeyBtn = $("#save-key-btn");
const toggleKeyVisBtn = $("#toggle-key-visibility");
const chatArea = $("#chat-area");
const welcomeCard = $("#welcome-card");
const userInput = $("#user-input");
const sendBtn = $("#send-btn");
const stopBtn = $("#stop-btn");
const clearBtn = $("#clear-btn");
const settingsBtn = $("#settings-btn");
const settingsModal = $("#settings-modal");
const settingsApiKey = $("#settings-api-key");
const saveSettingsBtn = $("#save-settings-btn");
const closeSettingsBtn = $("#close-settings-btn");
const toggleSettingsKey = $("#toggle-settings-key");
const statusOrb = $("#status-orb");
const headerStatus = $("#header-status");
const execLogToggle = $("#exec-log-toggle");
const execLogContent = $("#exec-log-content");
const execLogBadge = $("#exec-log-badge");

let agent = null;
let logCount = 0;

// ── Initialization ────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", async () => {
  // Check if API key exists
  chrome.runtime.sendMessage({ type: "GET_API_KEY" }, (res) => {
    if (res && res.isInitialized) {
      showMainScreen();
      if (settingsApiKey) settingsApiKey.value = res.apiKey;
    } else {
      showOnboarding();
    }
  });

  initAgent();
  bindEvents();
});

function initAgent() {
  agent = new JarvisAgent();

  agent.onStatusUpdate = (message, type) => {
    setStatus(message, type);
    if (type === "thinking" || type === "executing" || type === "planning" || type === "debugging") {
      showStatusInChat(message, type);
    }
  };

  agent.onStepUpdate = (step) => {
    addLogEntry(step);
  };

  agent.onResponse = (content) => {
    removeStatusMessages();
    addMessage("assistant", content);
    setStatus("Ready", "ready");
    sendBtn.classList.remove("hidden");
    stopBtn.classList.add("hidden");
  };
}

// ── Event Bindings ────────────────────────────────────────────
function bindEvents() {
  // Onboarding
  apiKeyInput.addEventListener("input", () => {
    saveKeyBtn.disabled = apiKeyInput.value.trim().length < 10;
  });

  saveKeyBtn.addEventListener("click", saveApiKey);

  toggleKeyVisBtn.addEventListener("click", () => {
    apiKeyInput.type = apiKeyInput.type === "password" ? "text" : "password";
  });

  // Chat
  sendBtn.addEventListener("click", sendMessage);
  stopBtn.addEventListener("click", () => {
    agent.abort();
    setStatus("Cancelled", "ready");
    sendBtn.classList.remove("hidden");
    stopBtn.classList.add("hidden");
  });

  userInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });

  userInput.addEventListener("input", autoResize);

  // Quick actions
  $$(".quick-action").forEach((btn) => {
    btn.addEventListener("click", () => {
      userInput.value = btn.dataset.prompt;
      sendMessage();
    });
  });

  // Clear
  clearBtn.addEventListener("click", () => {
    chatArea.innerHTML = "";
    chatArea.appendChild(welcomeCard);
    welcomeCard.classList.remove("hidden");
    execLogContent.innerHTML = "";
    logCount = 0;
    execLogBadge.textContent = "0";
    initAgent();
  });

  // Settings
  settingsBtn.addEventListener("click", () => settingsModal.classList.remove("hidden"));
  closeSettingsBtn.addEventListener("click", () => settingsModal.classList.add("hidden"));
  $(".modal-backdrop")?.addEventListener("click", () => settingsModal.classList.add("hidden"));

  toggleSettingsKey.addEventListener("click", () => {
    settingsApiKey.type = settingsApiKey.type === "password" ? "text" : "password";
  });

  saveSettingsBtn.addEventListener("click", () => {
    const key = settingsApiKey.value.trim();
    if (key) {
      chrome.runtime.sendMessage({ type: "SET_API_KEY", apiKey: key }, () => {
        settingsModal.classList.add("hidden");
      });
    }
  });

  // Execution log toggle
  execLogToggle.addEventListener("click", () => {
    execLogContent.classList.toggle("hidden");
    execLogToggle.classList.toggle("open");
  });
}

// ── Screen Management ─────────────────────────────────────────
function showOnboarding() {
  onboardingScreen.classList.remove("hidden");
  mainScreen.classList.add("hidden");
}

function showMainScreen() {
  onboardingScreen.classList.add("hidden");
  mainScreen.classList.remove("hidden");
  userInput.focus();
}

// ── API Key ───────────────────────────────────────────────────
function saveApiKey() {
  const key = apiKeyInput.value.trim();
  if (!key) return;
  chrome.runtime.sendMessage({ type: "SET_API_KEY", apiKey: key }, (res) => {
    if (res && res.success) {
      showMainScreen();
    }
  });
}

// ── Messaging ─────────────────────────────────────────────────
function sendMessage() {
  const text = userInput.value.trim();
  if (!text || agent.isRunning) return;

  // Hide welcome card
  welcomeCard.classList.add("hidden");

  addMessage("user", text);
  userInput.value = "";
  autoResize();

  // Toggle buttons
  sendBtn.classList.add("hidden");
  stopBtn.classList.remove("hidden");

  // Clear old log
  execLogContent.innerHTML = "";
  logCount = 0;
  execLogBadge.textContent = "0";

  agent.processUserMessage(text);
}

function addMessage(role, content) {
  const div = document.createElement("div");
  div.className = `message ${role}`;

  const label = document.createElement("div");
  label.className = "message-label";
  label.textContent = role === "user" ? "You" : "J.A.R.V.I.S.";

  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  bubble.innerHTML = formatMarkdown(content);

  div.appendChild(label);
  div.appendChild(bubble);
  chatArea.appendChild(div);
  scrollToBottom();
}

function showStatusInChat(message, type) {
  removeStatusMessages();
  const div = document.createElement("div");
  div.className = `status-message ${type === "error" ? "error" : ""}`;
  div.innerHTML = `<div class="status-dot"></div><span>${escapeHtml(message)}</span>`;
  div.id = "active-status";
  chatArea.appendChild(div);
  scrollToBottom();
}

function removeStatusMessages() {
  const existing = document.getElementById("active-status");
  if (existing) existing.remove();
}

// ── Status ────────────────────────────────────────────────────
function setStatus(message, type) {
  headerStatus.textContent = message;
  statusOrb.className = "status-orb";
  if (type === "thinking" || type === "executing" || type === "planning" || type === "debugging") {
    statusOrb.classList.add("thinking");
  } else if (type === "error") {
    statusOrb.classList.add("error");
  }
}

// ── Execution Log ─────────────────────────────────────────────
function addLogEntry(step) {
  let icon = "⚡";
  let cssClass = "";
  let text = "";

  switch (step.type) {
    case "plan":
      icon = "📋"; cssClass = "plan";
      text = `PLAN:\n${step.content}`;
      break;
    case "step_start":
      icon = "▶"; cssClass = "tool";
      text = `[${step.agent}] Step ${step.index}/${step.total}: ${step.action}`;
      break;
    case "step_complete":
      icon = "✅"; cssClass = "success";
      text = `Step ${step.index} complete: ${step.result}`;
      break;
    case "step_error":
      icon = "❌"; cssClass = "error";
      text = `Step ${step.index} error: ${step.error}`;
      break;
    case "tool_call":
      icon = "🔧"; cssClass = "tool";
      text = `[${step.agent}] ${step.tool}(${JSON.stringify(step.args).substring(0, 120)})`;
      break;
    default:
      text = JSON.stringify(step);
  }

  const entry = document.createElement("div");
  entry.className = `log-entry ${cssClass}`;
  entry.innerHTML = `<span class="log-icon">${icon}</span><span class="log-text">${escapeHtml(text)}</span>`;
  execLogContent.appendChild(entry);

  logCount++;
  execLogBadge.textContent = logCount;

  // Auto-open on first entry
  if (logCount === 1) {
    execLogContent.classList.remove("hidden");
    execLogToggle.classList.add("open");
  }

  execLogContent.scrollTop = execLogContent.scrollHeight;
}

// ── Helpers ───────────────────────────────────────────────────
function scrollToBottom() {
  chatArea.scrollTop = chatArea.scrollHeight;
}

function autoResize() {
  userInput.style.height = "auto";
  userInput.style.height = Math.min(userInput.scrollHeight, 120) + "px";
}

function escapeHtml(text) {
  const d = document.createElement("div");
  d.textContent = text;
  return d.innerHTML;
}

function formatMarkdown(text) {
  if (!text) return "";
  let html = escapeHtml(text);

  // Code blocks
  html = html.replace(/```(\w*)\n([\s\S]*?)```/g, '<pre><code>$2</code></pre>');
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");

  // Bold / Italic
  html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/\*(.+?)\*/g, "<em>$1</em>");

  // Links
  html = html.replace(
    /\[([^\]]+)\]\((https?:\/\/[^\)]+)\)/g,
    '<a href="$2" target="_blank">$1</a>'
  );
  // Bare URLs
  html = html.replace(
    /(https?:\/\/[^\s<]+)/g,
    '<a href="$1" target="_blank">$1</a>'
  );

  // Line breaks
  html = html.replace(/\n/g, "<br>");

  return html;
}
