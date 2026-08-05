/**
 * J.A.R.V.I.S. Chrome Extension — Service Worker (Background)
 * ============================================================
 * Central message broker and orchestrator.
 * Routes messages between side panel, content scripts, and sub-agents.
 */

// ── State ──────────────────────────────────────────────────────────
let apiKey = "";
let isInitialized = false;

// ── On Extension Icon Click → Open Side Panel ──────────────────────
chrome.sidePanel
  .setPanelBehavior({ openPanelOnActionClick: true })
  .catch((err) => console.error("[JARVIS] sidePanel error:", err));

// ── Initialize State ───────────────────────────────────────────────
async function initialize() {
  const data = await chrome.storage.local.get("openrouter_api_key");
  if (data.openrouter_api_key) {
    apiKey = data.openrouter_api_key;
    isInitialized = true;
    console.log("[JARVIS] API key loaded from storage.");
  }
}

// Run initialization immediately
initialize();

chrome.runtime.onInstalled.addListener(() => {
  console.log("[JARVIS] Extension installed/updated.");
  initialize();
});

chrome.storage.onChanged.addListener((changes) => {
  if (changes.openrouter_api_key) {
    apiKey = changes.openrouter_api_key.newValue || "";
    isInitialized = !!apiKey;
  }
});

// ── Message Router ─────────────────────────────────────────────────
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  (async () => {
    try {
      switch (message.type) {
        // ── API Key Management ──
        case "SET_API_KEY":
          apiKey = message.apiKey;
          await chrome.storage.local.set({ openrouter_api_key: apiKey });
          isInitialized = true;
          sendResponse({ success: true });
          break;

        case "GET_API_KEY":
          sendResponse({ apiKey, isInitialized });
          break;

        // ── LLM Call ──
        case "LLM_CALL":
          try {
            const result = await callOpenRouter(
              message.model,
              message.messages,
              message.tools,
              message.temperature
            );
            sendResponse({ success: true, data: result });
          } catch (err) {
            sendResponse({ success: false, error: err.message });
          }
          break;

        // ── Web Search (DuckDuckGo via HTML scraping) ──
        case "WEB_SEARCH":
          try {
            const results = await webSearch(message.query, message.numResults);
            sendResponse({ success: true, data: results });
          } catch (err) {
            sendResponse({ success: false, error: err.message });
          }
          break;

        // ── Visit URL (scrape page content) ──
        case "VISIT_URL":
          try {
            const content = await visitUrl(message.url);
            sendResponse({ success: true, data: content });
          } catch (err) {
            sendResponse({ success: false, error: err.message });
          }
          break;

        // ── Browser Automation → Forward to Content Script ──
        case "BROWSER_ACTION":
          try {
            const [tab] = await chrome.tabs.query({
              active: true,
              currentWindow: true,
            });
            if (!tab) {
              sendResponse({ success: false, error: "No active tab." });
              break;
            }

            // Inject content script if not already there
            try {
              await chrome.scripting.executeScript({
                target: { tabId: tab.id },
                files: ["content/content-script.js"],
              });
            } catch (_) {
              // Already injected or protected page
            }

            const response = await chrome.tabs.sendMessage(tab.id, {
              type: "EXECUTE_ACTION",
              action: message.action,
              params: message.params,
            });
            sendResponse(response);
          } catch (err) {
            sendResponse({ success: false, error: err.message });
          }
          break;

        // ── Navigate to URL ──
        case "NAVIGATE":
          try {
            const [tab] = await chrome.tabs.query({
              active: true,
              currentWindow: true,
            });
            if (tab) {
              await chrome.tabs.update(tab.id, { url: message.url });
              // Wait for page load
              await new Promise((resolve) => {
                const listener = (tabId, changeInfo) => {
                  if (tabId === tab.id && changeInfo.status === "complete") {
                    chrome.tabs.onUpdated.removeListener(listener);
                    resolve();
                  }
                };
                chrome.tabs.onUpdated.addListener(listener);
                // Timeout safety
                setTimeout(() => {
                  chrome.tabs.onUpdated.removeListener(listener);
                  resolve();
                }, 15000);
              });
              sendResponse({ success: true });
            } else {
              sendResponse({ success: false, error: "No active tab." });
            }
          } catch (err) {
            sendResponse({ success: false, error: err.message });
          }
          break;

        // ── Get Page Info ──
        case "GET_PAGE_INFO":
          try {
            const [tab] = await chrome.tabs.query({
              active: true,
              currentWindow: true,
            });
            if (tab) {
              sendResponse({
                success: true,
                data: { url: tab.url, title: tab.title },
              });
            } else {
              sendResponse({ success: false, error: "No active tab." });
            }
          } catch (err) {
            sendResponse({ success: false, error: err.message });
          }
          break;

        default:
          sendResponse({ success: false, error: `Unknown message type: ${message.type}` });
      }
    } catch (err) {
      sendResponse({ success: false, error: err.message });
    }
  })();
  return true; // Keep message channel open for async
});

// ═══════════════════════════════════════════════════════════════════
// OpenRouter API Call
// ═══════════════════════════════════════════════════════════════════
async function callOpenRouter(model, messages, tools = null, temperature = 0.5) {
  if (!apiKey) throw new Error("API key not set. Please configure your OpenRouter key.");

  const body = {
    model: model || "openrouter/auto",
    messages,
    temperature,
    max_tokens: 4096,
    stream: false,
  };

  if (tools && tools.length > 0) {
    body.tools = tools;
    body.tool_choice = "auto";
  }

  const response = await fetch("https://openrouter.ai/api/v1/chat/completions", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey}`,
      "Content-Type": "application/json",
      "HTTP-Referer": "chrome-extension://jarvis-agent",
      "X-Title": "JARVIS Chrome Extension",
    },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    const errText = await response.text();
    throw new Error(`OpenRouter API error (${response.status}): ${errText}`);
  }

  return await response.json();
}

// ═══════════════════════════════════════════════════════════════════
// Web Search (DuckDuckGo HTML scraping — no API key needed)
// ═══════════════════════════════════════════════════════════════════
async function webSearch(query, numResults = 5) {
  const encodedQuery = encodeURIComponent(query);

  // Strategy 1: DuckDuckGo HTML
  try {
    const ddgUrl = `https://html.duckduckgo.com/html/?q=${encodedQuery}`;
    const response = await fetch(ddgUrl, {
      headers: {
        "User-Agent":
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
      },
    });
    const html = await response.text();
    const results = parseDDGResults(html, numResults);
    if (results.length > 0) return results;
  } catch (e) {
    console.warn("[JARVIS] DDG search failed:", e);
  }

  // Strategy 2: Google scraping fallback
  try {
    const googleUrl = `https://www.google.com/search?q=${encodedQuery}&num=${numResults}`;
    const response = await fetch(googleUrl, {
      headers: {
        "User-Agent":
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
      },
    });
    const html = await response.text();
    return parseGoogleResults(html, numResults);
  } catch (e) {
    console.warn("[JARVIS] Google search also failed:", e);
    throw new Error("All search providers failed.");
  }
}

function parseDDGResults(html, max) {
  const results = [];
  // Parse DuckDuckGo HTML results
  const resultRegex =
    /<a[^>]*class="result__a"[^>]*href="([^"]*)"[^>]*>(.*?)<\/a>[\s\S]*?<a[^>]*class="result__snippet"[^>]*>(.*?)<\/a>/gi;
  let match;
  while ((match = resultRegex.exec(html)) !== null && results.length < max) {
    let url = match[1];
    // DDG wraps URLs in a redirect, extract the real one
    const udParam = url.match(/uddg=([^&]*)/);
    if (udParam) url = decodeURIComponent(udParam[1]);
    results.push({
      title: match[2].replace(/<[^>]*>/g, "").trim(),
      url: url,
      snippet: match[3].replace(/<[^>]*>/g, "").trim(),
    });
  }

  // Fallback: simpler parsing
  if (results.length === 0) {
    const linkRegex =
      /<a[^>]*class="result__a"[^>]*href="([^"]*)"[^>]*>([\s\S]*?)<\/a>/gi;
    while ((match = linkRegex.exec(html)) !== null && results.length < max) {
      let url = match[1];
      const udParam = url.match(/uddg=([^&]*)/);
      if (udParam) url = decodeURIComponent(udParam[1]);
      results.push({
        title: match[2].replace(/<[^>]*>/g, "").trim(),
        url: url,
        snippet: "",
      });
    }
  }

  return results;
}

function parseGoogleResults(html, max) {
  const results = [];
  // Very basic Google result parser
  const regex = /<a href="\/url\?q=([^&"]+).*?">(.*?)<\/a>/gi;
  let match;
  while ((match = regex.exec(html)) !== null && results.length < max) {
    const url = decodeURIComponent(match[1]);
    if (url.startsWith("http")) {
      results.push({
        title: match[2].replace(/<[^>]*>/g, "").trim(),
        url: url,
        snippet: "",
      });
    }
  }
  return results;
}

// ═══════════════════════════════════════════════════════════════════
// Visit URL — Fetch & extract text content
// ═══════════════════════════════════════════════════════════════════
async function visitUrl(url) {
  if (!url.startsWith("http")) url = "https://" + url;

  const response = await fetch(url, {
    headers: {
      "User-Agent":
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    },
  });

  if (!response.ok) throw new Error(`HTTP ${response.status}`);

  const html = await response.text();

  // Strip scripts, styles, nav, footer
  let cleaned = html
    .replace(/<script[\s\S]*?<\/script>/gi, "")
    .replace(/<style[\s\S]*?<\/style>/gi, "")
    .replace(/<nav[\s\S]*?<\/nav>/gi, "")
    .replace(/<footer[\s\S]*?<\/footer>/gi, "")
    .replace(/<header[\s\S]*?<\/header>/gi, "");

  // Strip all remaining tags
  cleaned = cleaned.replace(/<[^>]+>/g, " ");
  // Normalize whitespace
  cleaned = cleaned
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l)
    .join("\n");
  // Truncate
  return cleaned.substring(0, 8000);
}
