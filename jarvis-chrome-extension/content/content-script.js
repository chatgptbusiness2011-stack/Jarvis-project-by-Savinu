/**
 * J.A.R.V.I.S. Content Script — Browser Automation Layer
 * ========================================================
 * Injected into every page. Handles:
 * - Clicking elements
 * - Filling forms / typing text
 * - Scrolling
 * - Extracting page content
 * - Reading interactive elements
 * - Highlighting elements (visual feedback)
 */

// ── Prevent double-injection ──
if (!window.__jarvis_content_loaded) {
  window.__jarvis_content_loaded = true;
  let labeledElements = [];
  let labelsContainer = null;

  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message.type !== "EXECUTE_ACTION") return;

    (async () => {
      try {
        const result = await executeAction(message.action, message.params);
        sendResponse({ success: true, data: result });
      } catch (err) {
        sendResponse({ success: false, error: err.message });
      }
    })();
    return true;
  });

  // ═══════════════════════════════════════════════════════════════════
  // Action Dispatcher
  // ═══════════════════════════════════════════════════════════════════
  async function executeAction(action, params = {}) {
    switch (action) {
      case "click":
        return clickElement(params);
      case "type":
        return typeText(params);
      case "scroll":
        return scrollPage(params);
      case "extract_content":
        return extractContent(params);
      case "get_links":
        return getLinks(params);
      case "get_form_fields":
        return getFormFields(params);
      case "get_interactive_elements":
        return getInteractiveElements(params);
      case "read_page":
        return readPage(params);
      case "fill_form":
        return fillForm(params);
      case "select_option":
        return selectOption(params);
      case "hover":
        return hoverElement(params);
      case "wait":
        return waitForElement(params);
      case "screenshot_dom":
        return getPageSnapshot(params);
      default:
        throw new Error(`Unknown action: ${action}`);
    }
  }

  // ═══════════════════════════════════════════════════════════════════
  // Element Finder — Smart multi-strategy selector
  // ═══════════════════════════════════════════════════════════════════
  function findElement(params) {
    let el = null;

    // 0. By index (labeled elements)
    if (params.index !== undefined) {
      el = labeledElements[params.index];
      if (el) return el;
    }

    // 1. CSS selector
    if (params.selector) {
      el = document.querySelector(params.selector);
      if (el) return el;
    }

    // 2. By text content (fuzzy)
    if (params.text) {
      const text = params.text.toLowerCase().trim();
      const candidates = document.querySelectorAll(
        'a, button, input, label, span, div, h1, h2, h3, h4, h5, h6, li, p, [role="button"], [role="link"], [role="tab"], [role="menuitem"]'
      );
      for (const c of candidates) {
        const innerText = (c.innerText || c.textContent || "").toLowerCase().trim();
        const ariaLabel = (c.getAttribute("aria-label") || "").toLowerCase().trim();
        const title = (c.getAttribute("title") || "").toLowerCase().trim();
        const placeholder = (c.getAttribute("placeholder") || "").toLowerCase().trim();

        if (
          innerText === text ||
          innerText.includes(text) ||
          ariaLabel.includes(text) ||
          title.includes(text) ||
          placeholder.includes(text)
        ) {
          // Prefer visible, interactive elements
          if (c.offsetParent !== null || getComputedStyle(c).display !== "none") {
            return c;
          }
          if (!el) el = c; // fallback to hidden if none visible
        }
      }
      if (el) return el;
    }

    // 3. By XPath
    if (params.xpath) {
      const result = document.evaluate(
        params.xpath,
        document,
        null,
        XPathResult.FIRST_ORDERED_NODE_TYPE,
        null
      );
      if (result.singleNodeValue) return result.singleNodeValue;
    }

    // 4. By ID
    if (params.id) {
      el = document.getElementById(params.id);
      if (el) return el;
    }

    // 5. By name attribute
    if (params.name) {
      el = document.querySelector(`[name="${params.name}"]`);
      if (el) return el;
    }

    throw new Error(
      `Element not found. Tried: ${JSON.stringify(params).substring(0, 200)}`
    );
  }

  // ═══════════════════════════════════════════════════════════════════
  // Click
  // ═══════════════════════════════════════════════════════════════════
  function clickElement(params) {
    const el = findElement(params);
    highlightElement(el);

    // Scroll into view first
    el.scrollIntoView({ behavior: "smooth", block: "center" });

    // Use native click events for most realistic interaction
    const rect = el.getBoundingClientRect();
    const x = rect.left + rect.width / 2;
    const y = rect.top + rect.height / 2;

    el.dispatchEvent(
      new MouseEvent("mouseover", { bubbles: true, clientX: x, clientY: y })
    );
    el.dispatchEvent(
      new MouseEvent("mousedown", { bubbles: true, clientX: x, clientY: y })
    );
    el.dispatchEvent(
      new MouseEvent("mouseup", { bubbles: true, clientX: x, clientY: y })
    );
    el.dispatchEvent(
      new MouseEvent("click", { bubbles: true, clientX: x, clientY: y })
    );

    return `Clicked element: ${describeElement(el)}`;
  }

  // ═══════════════════════════════════════════════════════════════════
  // Type Text
  // ═══════════════════════════════════════════════════════════════════
  function typeText(params) {
    const el = findElement(params);
    highlightElement(el);
    el.scrollIntoView({ behavior: "smooth", block: "center" });

    // Focus the element
    el.focus();
    el.dispatchEvent(new Event("focus", { bubbles: true }));

    // Clear existing value if requested
    if (params.clear !== false) {
      if ("value" in el) {
        el.value = "";
      } else {
        el.textContent = "";
      }
      el.dispatchEvent(new Event("input", { bubbles: true }));
    }

    const text = params.value || params.text || "";

    // Type character by character for realistic interaction
    if ("value" in el) {
      el.value = text;
    } else {
      el.textContent = text;
    }

    // Fire all relevant events
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));

    // Submit form if Enter requested
    if (params.pressEnter) {
      el.dispatchEvent(
        new KeyboardEvent("keydown", {
          key: "Enter",
          code: "Enter",
          keyCode: 13,
          bubbles: true,
        })
      );
      el.dispatchEvent(
        new KeyboardEvent("keypress", {
          key: "Enter",
          code: "Enter",
          keyCode: 13,
          bubbles: true,
        })
      );
      el.dispatchEvent(
        new KeyboardEvent("keyup", {
          key: "Enter",
          code: "Enter",
          keyCode: 13,
          bubbles: true,
        })
      );

      // Also try submitting the parent form
      const form = el.closest("form");
      if (form) {
        form.dispatchEvent(new Event("submit", { bubbles: true }));
      }
    }

    return `Typed "${text}" into ${describeElement(el)}`;
  }

  // ═══════════════════════════════════════════════════════════════════
  // Scroll
  // ═══════════════════════════════════════════════════════════════════
  function scrollPage(params) {
    const direction = (params.direction || "down").toLowerCase();
    const amount = params.amount || 500;

    switch (direction) {
      case "down":
        window.scrollBy({ top: amount, behavior: "smooth" });
        break;
      case "up":
        window.scrollBy({ top: -amount, behavior: "smooth" });
        break;
      case "top":
        window.scrollTo({ top: 0, behavior: "smooth" });
        break;
      case "bottom":
        window.scrollTo({
          top: document.body.scrollHeight,
          behavior: "smooth",
        });
        break;
      case "left":
        window.scrollBy({ left: -amount, behavior: "smooth" });
        break;
      case "right":
        window.scrollBy({ left: amount, behavior: "smooth" });
        break;
      default:
        window.scrollBy({ top: amount, behavior: "smooth" });
    }

    return `Scrolled ${direction} by ${amount}px. Page at ${Math.round(
      (window.scrollY / (document.body.scrollHeight - window.innerHeight)) * 100
    )}%`;
  }

  // ═══════════════════════════════════════════════════════════════════
  // Extract Content
  // ═══════════════════════════════════════════════════════════════════
  function extractContent(params) {
    let root = document.body;
    if (params.selector) {
      root = document.querySelector(params.selector) || document.body;
    }

    // Clone and clean
    const clone = root.cloneNode(true);
    clone
      .querySelectorAll("script, style, nav, footer, header, iframe, noscript")
      .forEach((el) => el.remove());

    let text = clone.innerText || clone.textContent || "";
    text = text
      .split("\n")
      .map((l) => l.trim())
      .filter((l) => l)
      .join("\n");

    // Truncate
    const maxLen = params.maxLength || 6000;
    if (text.length > maxLen) {
      text = text.substring(0, maxLen) + "\n... [truncated]";
    }

    return text;
  }

  // ═══════════════════════════════════════════════════════════════════
  // Get Links
  // ═══════════════════════════════════════════════════════════════════
  function getLinks(params) {
    const max = params.max || 20;
    const links = Array.from(document.querySelectorAll("a[href]"))
      .filter((a) => {
        const href = a.href;
        return (
          href &&
          !href.startsWith("javascript:") &&
          !href.startsWith("#") &&
          a.offsetParent !== null
        );
      })
      .slice(0, max)
      .map((a) => ({
        text: (a.innerText || a.textContent || "").trim().substring(0, 100),
        href: a.href,
      }));

    return JSON.stringify(links, null, 2);
  }

  // ═══════════════════════════════════════════════════════════════════
  // Get Form Fields
  // ═══════════════════════════════════════════════════════════════════
  function getFormFields() {
    const fields = Array.from(
      document.querySelectorAll("input, textarea, select, [contenteditable]")
    )
      .filter((el) => el.offsetParent !== null)
      .map((el) => ({
        tag: el.tagName.toLowerCase(),
        type: el.type || "",
        name: el.name || "",
        id: el.id || "",
        placeholder: el.placeholder || "",
        value: el.value || "",
        label:
          el.labels && el.labels[0]
            ? el.labels[0].textContent.trim()
            : "",
        ariaLabel: el.getAttribute("aria-label") || "",
      }));

    return JSON.stringify(fields, null, 2);
  }

  // ═══════════════════════════════════════════════════════════════════
  // Get Interactive Elements (buttons, links, inputs)
  // ═══════════════════════════════════════════════════════════════════
  function getInteractiveElements() {
    clearLabels();

    const elements = Array.from(
      document.querySelectorAll(
        'a, button, input, textarea, select, [role="button"], [role="link"], [role="tab"], [onclick]'
      )
    )
      .filter((el) => {
        const style = getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        return (
          el.offsetParent !== null &&
          style.display !== "none" &&
          style.visibility !== "hidden" &&
          rect.width > 0 &&
          rect.height > 0
        );
      })
      .slice(0, 80);

    labeledElements = elements;
    createLabels(elements);

    return JSON.stringify(
      elements.map((el, i) => ({
        index: i,
        tag: el.tagName.toLowerCase(),
        type: el.type || "",
        text: (el.innerText || el.textContent || "").trim().substring(0, 80),
        id: el.id || "",
        ariaLabel: el.getAttribute("aria-label") || "",
        role: el.getAttribute("role") || "",
      })),
      null,
      2
    );
  }

  function createLabels(elements) {
    if (!labelsContainer) {
      labelsContainer = document.createElement("div");
      labelsContainer.id = "jarvis-labels-container";
      document.body.appendChild(labelsContainer);
    }

    elements.forEach((el, i) => {
      const rect = el.getBoundingClientRect();
      const label = document.createElement("div");
      label.className = "jarvis-label";
      label.textContent = i;
      label.style.top = `${rect.top + window.scrollY}px`;
      label.style.left = `${rect.left + window.scrollX}px`;
      labelsContainer.appendChild(label);
    });
  }

  function clearLabels() {
    if (labelsContainer) {
      labelsContainer.innerHTML = "";
    }
    labeledElements = [];
  }

  // ═══════════════════════════════════════════════════════════════════
  // Read Page (high-level summary for the agent)
  // ═══════════════════════════════════════════════════════════════════
  function readPage() {
    const title = document.title;
    const url = window.location.href;
    const meta =
      document.querySelector('meta[name="description"]')?.content || "";

    const headings = Array.from(
      document.querySelectorAll("h1, h2, h3")
    )
      .slice(0, 10)
      .map((h) => `${h.tagName}: ${h.textContent.trim().substring(0, 100)}`)
      .join("\n");

    const mainContent = extractContent({ maxLength: 3000 });
    const forms = getFormFields();
    const interactiveCount = document.querySelectorAll(
      'a, button, input, textarea, select, [role="button"]'
    ).length;

    return JSON.stringify({
      title,
      url,
      metaDescription: meta,
      headings,
      mainContent: mainContent.substring(0, 2000),
      formFieldCount: JSON.parse(forms).length,
      interactiveElementCount: interactiveCount,
      scrollPosition: `${Math.round(
        (window.scrollY /
          Math.max(1, document.body.scrollHeight - window.innerHeight)) *
          100
      )}%`,
      pageHeight: document.body.scrollHeight,
    });
  }

  // ═══════════════════════════════════════════════════════════════════
  // Fill Form (multi-field)
  // ═══════════════════════════════════════════════════════════════════
  function fillForm(params) {
    const fields = params.fields || {};
    const results = [];

    for (const [key, value] of Object.entries(fields)) {
      try {
        const el =
          document.querySelector(`[name="${key}"]`) ||
          document.querySelector(`#${key}`) ||
          document.querySelector(`[placeholder*="${key}" i]`);

        if (!el) {
          results.push(`❌ Field "${key}" not found`);
          continue;
        }

        el.focus();
        el.value = value;
        el.dispatchEvent(new Event("input", { bubbles: true }));
        el.dispatchEvent(new Event("change", { bubbles: true }));
        highlightElement(el);
        results.push(`✅ Set "${key}" = "${value}"`);
      } catch (e) {
        results.push(`❌ Error on "${key}": ${e.message}`);
      }
    }

    return results.join("\n");
  }

  // ═══════════════════════════════════════════════════════════════════
  // Select Option (dropdown)
  // ═══════════════════════════════════════════════════════════════════
  function selectOption(params) {
    const el = findElement(params);
    if (el.tagName.toLowerCase() !== "select") {
      throw new Error("Element is not a <select> dropdown.");
    }

    const value = params.value || params.text;
    let found = false;

    for (const opt of el.options) {
      if (
        opt.value === value ||
        opt.textContent.trim().toLowerCase() === value.toLowerCase()
      ) {
        opt.selected = true;
        found = true;
        break;
      }
    }

    if (!found) throw new Error(`Option "${value}" not found in dropdown.`);

    el.dispatchEvent(new Event("change", { bubbles: true }));
    highlightElement(el);
    return `Selected "${value}" in ${describeElement(el)}`;
  }

  // ═══════════════════════════════════════════════════════════════════
  // Hover
  // ═══════════════════════════════════════════════════════════════════
  function hoverElement(params) {
    const el = findElement(params);
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.dispatchEvent(new MouseEvent("mouseenter", { bubbles: true }));
    el.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
    highlightElement(el);
    return `Hovered over ${describeElement(el)}`;
  }

  // ═══════════════════════════════════════════════════════════════════
  // Wait for Element
  // ═══════════════════════════════════════════════════════════════════
  async function waitForElement(params) {
    const timeout = params.timeout || 5000;
    const selector = params.selector;
    const start = Date.now();

    return new Promise((resolve, reject) => {
      const check = () => {
        const el = document.querySelector(selector);
        if (el) {
          resolve(`Element found: ${describeElement(el)}`);
        } else if (Date.now() - start > timeout) {
          reject(new Error(`Timeout waiting for "${selector}"`));
        } else {
          setTimeout(check, 200);
        }
      };
      check();
    });
  }

  // ═══════════════════════════════════════════════════════════════════
  // Page Snapshot (structured DOM summary)
  // ═══════════════════════════════════════════════════════════════════
  function getPageSnapshot() {
    return readPage();
  }

  // ═══════════════════════════════════════════════════════════════════
  // Utilities
  // ═══════════════════════════════════════════════════════════════════
  function describeElement(el) {
    const tag = el.tagName.toLowerCase();
    const id = el.id ? `#${el.id}` : "";
    const text = (el.innerText || el.textContent || "").trim().substring(0, 50);
    const type = el.type ? `[type="${el.type}"]` : "";
    return `<${tag}${id}${type}>${text ? ` "${text}"` : ""}`;
  }

  function highlightElement(el) {
    el.classList.add("jarvis-highlight");
    setTimeout(() => {
      el.classList.remove("jarvis-highlight");
    }, 2000);
  }
}
