/**
 * J.A.R.V.I.S. Chrome Extension — Agent Core
 * =============================================
 * Multi-agent orchestrator with 4 sub-agents:
 *   1. Planner    — Decomposes tasks into steps
 *   2. Navigator  — Controls the browser (clicks, types, scrolls)
 *   3. Researcher — Deep web search and content extraction
 *   4. Debugger   — Solves errors, retries, and self-heals
 *
 * Model routing:
 *   Planner & Navigator → openrouter/free
 *   Researcher & Debugger → minimax/minimax-m2.5:free
 */

// ── Model Configuration ───────────────────────────────────────────
const MODELS = {
  planner: "openrouter/free",
  navigator: "openrouter/free",
  researcher: "openrouter/free",
  debugger: "openrouter/free",
};

// ── Tool Definitions ──────────────────────────────────────────────
const NAVIGATOR_TOOLS = [
  {
    type: "function",
    function: {
      name: "navigate",
      description: "Navigate the browser to a URL.",
      parameters: {
        type: "object",
        properties: {
          url: { type: "string", description: "The URL to navigate to." },
        },
        required: ["url"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "click",
      description:
        "Click an element on the page. Use 'text' to find by visible text, 'selector' for CSS, or 'index' if you previously called get_interactive_elements.",
      parameters: {
        type: "object",
        properties: {
          text: {
            type: "string",
            description: "Visible text of the element to click.",
          },
          selector: {
            type: "string",
            description: "CSS selector of the element.",
          },
          id: { type: "string", description: "ID of the element." },
          index: {
            type: "integer",
            description: "The numeric index (label) of the element from get_interactive_elements.",
          },
        },
      },
    },
  },
  {
    type: "function",
    function: {
      name: "type_text",
      description:
        "Type text into an input field. Find by selector, name, id, or placeholder text.",
      parameters: {
        type: "object",
        properties: {
          selector: { type: "string", description: "CSS selector of the input." },
          name: { type: "string", description: "Name attribute of the input." },
          id: { type: "string", description: "ID of the input." },
          index: {
            type: "integer",
            description: "The numeric index (label) of the input element.",
          },
          text: {
            type: "string",
            description:
              "Placeholder or label text to find the input by.",
          },
          value: {
            type: "string",
            description: "The text to type into the field.",
          },
          pressEnter: {
            type: "boolean",
            description: "Press Enter after typing.",
          },
          clear: {
            type: "boolean",
            description: "Clear existing content before typing (default: true).",
          },
        },
        required: ["value"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "scroll",
      description: "Scroll the page.",
      parameters: {
        type: "object",
        properties: {
          direction: {
            type: "string",
            enum: ["up", "down", "top", "bottom"],
            description: "Scroll direction.",
          },
          amount: {
            type: "integer",
            description: "Pixels to scroll (default 500).",
          },
        },
      },
    },
  },
  {
    type: "function",
    function: {
      name: "read_page",
      description:
        "Read the current page's content, headings, forms, and interactive elements.",
      parameters: { type: "object", properties: {} },
    },
  },
  {
    type: "function",
    function: {
      name: "get_interactive_elements",
      description:
        "List all visible buttons, links, inputs, and other interactive elements on the page. This will also visually label them with numbers on the screen.",
      parameters: { type: "object", properties: {} },
    },
  },
  {
    type: "function",
    function: {
      name: "fill_form",
      description: "Fill multiple form fields at once.",
      parameters: {
        type: "object",
        properties: {
          fields: {
            type: "object",
            description:
              'Key-value pairs of field names/ids to values. Example: {"email": "user@mail.com", "password": "secret"}',
          },
        },
        required: ["fields"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "select_option",
      description: "Select an option from a dropdown.",
      parameters: {
        type: "object",
        properties: {
          selector: { type: "string" },
          name: { type: "string" },
          id: { type: "string" },
          value: {
            type: "string",
            description: "The option value or text to select.",
          },
        },
        required: ["value"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "extract_content",
      description: "Extract text content from a specific section of the page.",
      parameters: {
        type: "object",
        properties: {
          selector: {
            type: "string",
            description: "CSS selector of the section to extract. Omit for full page.",
          },
          maxLength: {
            type: "integer",
            description: "Max characters to return (default 6000).",
          },
        },
      },
    },
  },
  {
    type: "function",
    function: {
      name: "wait_for",
      description: "Wait for an element to appear on the page.",
      parameters: {
        type: "object",
        properties: {
          selector: { type: "string", description: "CSS selector to wait for." },
          timeout: {
            type: "integer",
            description: "Max milliseconds to wait (default 5000).",
          },
        },
        required: ["selector"],
      },
    },
  },
];

const RESEARCHER_TOOLS = [
  {
    type: "function",
    function: {
      name: "web_search",
      description:
        "Search the web for information. Returns titles, URLs, and snippets.",
      parameters: {
        type: "object",
        properties: {
          query: { type: "string", description: "Search query." },
          num_results: {
            type: "integer",
            description: "Number of results (default 5).",
          },
        },
        required: ["query"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "visit_url",
      description:
        "Fetch and extract the text content of a web page (background, does NOT navigate the browser tab).",
      parameters: {
        type: "object",
        properties: {
          url: { type: "string", description: "URL to fetch content from." },
        },
        required: ["url"],
      },
    },
  },
];

// ── System Prompts ────────────────────────────────────────────────
const SYSTEM_PROMPTS = {
  planner: `You are the JARVIS Planner Agent. You decompose user tasks into a clear, ordered sequence of steps.

RULES:
- Output a numbered step list as a JSON array of objects.
- Each step has: "agent" (navigator, researcher, or debugger), "action" (a clear instruction), and "details" (extra context).
- Keep steps minimal and focused. Prefer fewer, well-defined steps.
- If the task is purely informational (research, lookup), use "researcher" steps.
- If the task requires browser interaction (navigating, clicking, filling forms), use "navigator" steps.
- You may combine both if needed.
- Always respond with ONLY valid JSON: { "plan": [...steps], "summary": "..." }

EXAMPLE:
User: "Search for the latest SpaceX launch and tell me the date"
Response:
{
  "plan": [
    {"agent": "researcher", "action": "Search the web for 'latest SpaceX launch date 2026'", "details": "Get the most recent launch info"},
    {"agent": "researcher", "action": "Visit the most relevant URL from search results", "details": "Extract the specific launch date"}
  ],
  "summary": "I'll search for the latest SpaceX launch and extract the date from the results."
}`,

  navigator: `You are the JARVIS Navigator Agent. You control the user's Chrome browser to complete tasks.

RULES:
- You can navigate to URLs, click elements, type text, scroll, read pages, fill forms, and interact with any web element.
- Before interacting with a page, use "get_interactive_elements" to see a list of all clickable items.
- Elements will be labeled with [index] numbers. You should PREFER clicking by "index" for maximum reliability.
- Be precise with element identification: use index, visible text, or CSS selectors.
- After completing an action, report what happened concisely.
- If an action fails, explain why and suggest an alternative approach.
- You interact with the browser like a real human user would.
- ALWAYS check the current page state before taking actions.`,

  researcher: `You are the JARVIS Researcher Agent. You gather information through web searches and content extraction.

RULES:
- Use "web_search" to find relevant pages.
- Use "visit_url" to fetch and read full page content (this does NOT navigate the user's browser tab — it fetches in the background).
- Synthesize findings into a clear, factual summary.
- Always cite sources with URLs.
- If initial search results aren't sufficient, refine your query and search again.
- Focus on accuracy and relevance.
- Return your final findings as a structured text response.`,

  debugger: `You are the JARVIS Debugger Agent. You analyze errors and fix problems encountered during task execution.

RULES:
- When given an error context, analyze the root cause.
- Suggest concrete fixes or alternative approaches.
- If the issue is with a web page, examine the page state and suggest new selectors or interactions.
- If the issue is an API error, explain the error and suggest retries or workarounds.
- Always provide actionable output: either a fixed plan or specific instructions for the navigator.
- You can also use web search to look up solutions to errors.`,
};

// ═══════════════════════════════════════════════════════════════════
// Agent Orchestrator Class
// ═══════════════════════════════════════════════════════════════════
class JarvisAgent {
  constructor() {
    this.conversationHistory = [];
    this.isRunning = false;
    this.onStatusUpdate = null; // callback(status, type)
    this.onStepUpdate = null; // callback(step)
    this.onResponse = null; // callback(response)
    this.abortController = null;
  }

  // ── Main Entry Point ──────────────────────────────────────────
  async processUserMessage(userMessage) {
    if (this.isRunning) {
      this._status("Already processing a task. Please wait.", "warning");
      return;
    }

    this.isRunning = true;
    this.abortController = new AbortController();

    try {
      this._status("Planning task...", "thinking");

      // Step 1: Planner decomposes the task
      const plan = await this._runPlanner(userMessage);
      if (!plan || !plan.plan || plan.plan.length === 0) {
        // No plan needed — simple conversational response
        const directResponse = await this._directResponse(userMessage);
        this._respond(directResponse);
        return;
      }

      this._status(plan.summary || "Executing plan...", "planning");
      this._step({
        type: "plan",
        content: plan.plan.map((s, i) => `${i + 1}. [${s.agent}] ${s.action}`).join("\n"),
      });

      // Step 2: Execute each step sequentially
      const results = [];
      for (let i = 0; i < plan.plan.length; i++) {
        if (this.abortController.signal.aborted) {
          this._status("Task cancelled.", "cancelled");
          return;
        }

        const step = plan.plan[i];
        this._status(
          `Step ${i + 1}/${plan.plan.length}: ${step.action}`,
          "executing"
        );
        this._step({
          type: "step_start",
          index: i + 1,
          total: plan.plan.length,
          agent: step.agent,
          action: step.action,
        });

        let stepResult;
        try {
          stepResult = await this._executeStep(step, results);
          results.push({
            step: i + 1,
            agent: step.agent,
            action: step.action,
            result: stepResult,
            success: true,
          });

          this._step({
            type: "step_complete",
            index: i + 1,
            success: true,
            result:
              typeof stepResult === "string"
                ? stepResult.substring(0, 300)
                : JSON.stringify(stepResult).substring(0, 300),
          });
        } catch (err) {
          // Step 3: Debugger attempts to fix the error
          this._status(`Error on step ${i + 1}. Debugging...`, "debugging");
          this._step({
            type: "step_error",
            index: i + 1,
            error: err.message,
          });

          try {
            const fix = await this._runDebugger(step, err, results);
            results.push({
              step: i + 1,
              agent: "debugger",
              action: `Fix for: ${step.action}`,
              result: fix,
              success: true,
            });
          } catch (debugErr) {
            results.push({
              step: i + 1,
              agent: step.agent,
              action: step.action,
              result: `Error: ${err.message}. Debug attempt: ${debugErr.message}`,
              success: false,
            });
          }
        }
      }

      // Step 4: Synthesize final response
      this._status("Synthesizing results...", "thinking");
      const finalResponse = await this._synthesizeResponse(
        userMessage,
        plan,
        results
      );
      this._respond(finalResponse);
    } catch (err) {
      this._status(`Error: ${err.message}`, "error");
      this._respond(
        `I encountered an error while processing your request: ${err.message}`
      );
    } finally {
      this.isRunning = false;
    }
  }

  // ── Abort current task ────────────────────────────────────────
  abort() {
    if (this.abortController) {
      this.abortController.abort();
    }
    this.isRunning = false;
  }

  // ── Planner Agent ─────────────────────────────────────────────
  async _runPlanner(userMessage) {
    const messages = [
      { role: "system", content: SYSTEM_PROMPTS.planner },
      { role: "user", content: userMessage },
    ];

    const response = await this._callLLM(MODELS.planner, messages);
    const content = response.choices?.[0]?.message?.content || "";

    try {
      // Extract JSON from the response (handle markdown code blocks)
      let jsonStr = content;
      const jsonMatch = content.match(/```(?:json)?\s*([\s\S]*?)```/);
      if (jsonMatch) jsonStr = jsonMatch[1];

      // Find the JSON object
      const objMatch = jsonStr.match(/\{[\s\S]*\}/);
      if (objMatch) {
        return JSON.parse(objMatch[0]);
      }
    } catch (e) {
      console.warn("[JARVIS Planner] Failed to parse plan JSON:", e);
    }

    // If we can't parse a plan, return null (will trigger direct response)
    return null;
  }

  // ── Direct Response (no plan needed) ─────────────────────────
  async _directResponse(userMessage) {
    const messages = [
      {
        role: "system",
        content:
          "You are JARVIS, a highly capable AI assistant living in the user's Chrome browser. Answer directly, concisely, and helpfully. You have the personality of a professional, witty butler-AI.",
      },
      { role: "user", content: userMessage },
    ];

    const response = await this._callLLM(MODELS.planner, messages);
    return response.choices?.[0]?.message?.content || "I couldn't generate a response.";
  }

  // ── Execute a single step ─────────────────────────────────────
  async _executeStep(step, previousResults) {
    const contextSummary =
      previousResults.length > 0
        ? `\n\nPrevious step results:\n${previousResults
            .map((r) => `Step ${r.step} [${r.agent}]: ${typeof r.result === 'string' ? r.result.substring(0, 500) : JSON.stringify(r.result).substring(0, 500)}`)
            .join("\n")}`
        : "";

    switch (step.agent) {
      case "navigator":
        return this._runNavigator(step.action + contextSummary, step.details);
      case "researcher":
        return this._runResearcher(step.action + contextSummary, step.details);
      case "debugger":
        return this._runDebuggerStep(step.action + contextSummary);
      default:
        throw new Error(`Unknown agent: ${step.agent}`);
    }
  }

  // ── Navigator Agent ───────────────────────────────────────────
  async _runNavigator(instruction, details) {
    const messages = [
      { role: "system", content: SYSTEM_PROMPTS.navigator },
      {
        role: "user",
        content: `Task: ${instruction}${details ? `\nDetails: ${details}` : ""}`,
      },
    ];

    // Navigator runs in a tool-calling loop
    let iteration = 0;
    const maxIterations = 8;

    while (iteration < maxIterations) {
      iteration++;

      const response = await this._callLLM(
        MODELS.navigator,
        messages,
        NAVIGATOR_TOOLS
      );
      const choice = response.choices?.[0];
      if (!choice) throw new Error("No response from Navigator model.");

      const assistantMsg = choice.message;

      // Add assistant message to history
      const msgToAdd = { role: "assistant" };
      if (assistantMsg.content) msgToAdd.content = assistantMsg.content;
      if (assistantMsg.tool_calls) msgToAdd.tool_calls = assistantMsg.tool_calls;
      messages.push(msgToAdd);

      // If no tool calls, we're done
      if (!assistantMsg.tool_calls || assistantMsg.tool_calls.length === 0) {
        return assistantMsg.content || "Navigation action completed.";
      }

      // Execute tool calls
      for (const tc of assistantMsg.tool_calls) {
        const name = tc.function.name;
        const args = JSON.parse(tc.function.arguments || "{}");
        let result;

        this._step({
          type: "tool_call",
          agent: "navigator",
          tool: name,
          args: args,
        });

        try {
          result = await this._executeBrowserTool(name, args);
        } catch (e) {
          result = `Error: ${e.message}`;
        }

        messages.push({
          role: "tool",
          tool_call_id: tc.id,
          content: typeof result === "string" ? result : JSON.stringify(result),
        });
      }
    }

    return "Navigator reached maximum iterations.";
  }

  // ── Researcher Agent ──────────────────────────────────────────
  async _runResearcher(instruction, details) {
    const messages = [
      { role: "system", content: SYSTEM_PROMPTS.researcher },
      {
        role: "user",
        content: `Research task: ${instruction}${details ? `\nDetails: ${details}` : ""}`,
      },
    ];

    let iteration = 0;
    const maxIterations = 5;

    while (iteration < maxIterations) {
      iteration++;

      const response = await this._callLLM(
        MODELS.researcher,
        messages,
        RESEARCHER_TOOLS
      );
      const choice = response.choices?.[0];
      if (!choice) throw new Error("No response from Researcher model.");

      const assistantMsg = choice.message;

      const msgToAdd = { role: "assistant" };
      if (assistantMsg.content) msgToAdd.content = assistantMsg.content;
      if (assistantMsg.tool_calls) msgToAdd.tool_calls = assistantMsg.tool_calls;
      messages.push(msgToAdd);

      if (!assistantMsg.tool_calls || assistantMsg.tool_calls.length === 0) {
        return assistantMsg.content || "Research completed.";
      }

      for (const tc of assistantMsg.tool_calls) {
        const name = tc.function.name;
        const args = JSON.parse(tc.function.arguments || "{}");
        let result;

        this._step({
          type: "tool_call",
          agent: "researcher",
          tool: name,
          args: args,
        });

        try {
          result = await this._executeSearchTool(name, args);
        } catch (e) {
          result = `Error: ${e.message}`;
        }

        messages.push({
          role: "tool",
          tool_call_id: tc.id,
          content: typeof result === "string" ? result : JSON.stringify(result),
        });
      }
    }

    return "Researcher reached maximum iterations.";
  }

  // ── Debugger Agent ────────────────────────────────────────────
  async _runDebugger(failedStep, error, previousResults) {
    const context = `
Failed Step: ${failedStep.action}
Error: ${error.message}
Agent: ${failedStep.agent}
Previous Results: ${previousResults.map((r) => `[${r.agent}] ${r.action}: ${typeof r.result === 'string' ? r.result.substring(0, 200) : 'completed'}`).join("\n")}
    `.trim();

    const messages = [
      { role: "system", content: SYSTEM_PROMPTS.debugger },
      { role: "user", content: `Diagnose and fix this error:\n${context}` },
    ];

    const response = await this._callLLM(
      MODELS.debugger,
      messages,
      RESEARCHER_TOOLS
    );
    const choice = response.choices?.[0];
    if (!choice) throw new Error("Debugger returned no response.");

    const assistantMsg = choice.message;

    // If debugger wants to search for solutions
    if (assistantMsg.tool_calls && assistantMsg.tool_calls.length > 0) {
      for (const tc of assistantMsg.tool_calls) {
        const name = tc.function.name;
        const args = JSON.parse(tc.function.arguments || "{}");
        let result;

        try {
          result = await this._executeSearchTool(name, args);
        } catch (e) {
          result = `Error: ${e.message}`;
        }

        messages.push({
          role: "assistant",
          tool_calls: [tc],
        });
        messages.push({
          role: "tool",
          tool_call_id: tc.id,
          content: typeof result === "string" ? result : JSON.stringify(result),
        });
      }

      // Get final analysis
      const followup = await this._callLLM(MODELS.debugger, messages);
      return followup.choices?.[0]?.message?.content || "Debug analysis complete.";
    }

    return assistantMsg.content || "No fix suggested.";
  }

  async _runDebuggerStep(instruction) {
    const messages = [
      { role: "system", content: SYSTEM_PROMPTS.debugger },
      { role: "user", content: instruction },
    ];
    const response = await this._callLLM(MODELS.debugger, messages);
    return response.choices?.[0]?.message?.content || "Debug step complete.";
  }

  // ── Final Synthesis ───────────────────────────────────────────
  async _synthesizeResponse(userMessage, plan, results) {
    const resultsSummary = results
      .map(
        (r) =>
          `Step ${r.step} [${r.agent}] ${r.success ? "✅" : "❌"}: ${
            typeof r.result === "string"
              ? r.result.substring(0, 800)
              : JSON.stringify(r.result).substring(0, 800)
          }`
      )
      .join("\n\n");

    const messages = [
      {
        role: "system",
        content:
          "You are JARVIS. Synthesize the results of your sub-agents into a clear, helpful final response for the user. Be concise but thorough. Format with markdown if helpful. Include sources/URLs when available.",
      },
      {
        role: "user",
        content: `Original request: "${userMessage}"

Plan executed:
${plan.plan.map((s, i) => `${i + 1}. [${s.agent}] ${s.action}`).join("\n")}

Results:
${resultsSummary}

Provide a final, user-friendly response.`,
      },
    ];

    const response = await this._callLLM(MODELS.planner, messages);
    return response.choices?.[0]?.message?.content || "Task completed.";
  }

  // ═══════════════════════════════════════════════════════════════════
  // Tool Execution Bridge
  // ═══════════════════════════════════════════════════════════════════
  async _executeBrowserTool(name, args) {
    switch (name) {
      case "navigate":
        return this._sendToBackground("NAVIGATE", { url: args.url });
      case "click":
        return this._sendToBackground("BROWSER_ACTION", {
          action: "click",
          params: args,
        });
      case "type_text":
        return this._sendToBackground("BROWSER_ACTION", {
          action: "type",
          params: args,
        });
      case "scroll":
        return this._sendToBackground("BROWSER_ACTION", {
          action: "scroll",
          params: args,
        });
      case "read_page":
        return this._sendToBackground("BROWSER_ACTION", {
          action: "read_page",
          params: {},
        });
      case "get_interactive_elements":
        return this._sendToBackground("BROWSER_ACTION", {
          action: "get_interactive_elements",
          params: {},
        });
      case "fill_form":
        return this._sendToBackground("BROWSER_ACTION", {
          action: "fill_form",
          params: args,
        });
      case "select_option":
        return this._sendToBackground("BROWSER_ACTION", {
          action: "select_option",
          params: args,
        });
      case "extract_content":
        return this._sendToBackground("BROWSER_ACTION", {
          action: "extract_content",
          params: args,
        });
      case "wait_for":
        return this._sendToBackground("BROWSER_ACTION", {
          action: "wait",
          params: { selector: args.selector, timeout: args.timeout },
        });
      default:
        throw new Error(`Unknown browser tool: ${name}`);
    }
  }

  async _executeSearchTool(name, args) {
    switch (name) {
      case "web_search":
        return this._sendToBackground("WEB_SEARCH", {
          query: args.query,
          numResults: args.num_results || 5,
        });
      case "visit_url":
        return this._sendToBackground("VISIT_URL", { url: args.url });
      default:
        throw new Error(`Unknown search tool: ${name}`);
    }
  }

  // ── Message Bridge to Background ──────────────────────────────
  async _sendToBackground(type, data = {}) {
    return new Promise((resolve, reject) => {
      chrome.runtime.sendMessage({ type, ...data }, (response) => {
        if (chrome.runtime.lastError) {
          reject(new Error(chrome.runtime.lastError.message));
          return;
        }
        if (!response) {
          reject(new Error("No response from background."));
          return;
        }
        if (!response.success) {
          reject(new Error(response.error || "Unknown error"));
          return;
        }
        resolve(response.data);
      });
    });
  }

  // ── LLM Call ──────────────────────────────────────────────────
  async _callLLM(model, messages, tools = null) {
    return new Promise((resolve, reject) => {
      chrome.runtime.sendMessage(
        {
          type: "LLM_CALL",
          model,
          messages,
          tools,
          temperature: 0.5,
        },
        (response) => {
          if (chrome.runtime.lastError) {
            reject(new Error(chrome.runtime.lastError.message));
            return;
          }
          if (!response || !response.success) {
            reject(new Error(response?.error || "LLM call failed."));
            return;
          }
          resolve(response.data);
        }
      );
    });
  }

  // ── Callbacks ─────────────────────────────────────────────────
  _status(message, type) {
    if (this.onStatusUpdate) this.onStatusUpdate(message, type);
  }

  _step(data) {
    if (this.onStepUpdate) this.onStepUpdate(data);
  }

  _respond(content) {
    if (this.onResponse) this.onResponse(content);
    this.isRunning = false;
  }
}

// Export as global for the side panel
window.JarvisAgent = JarvisAgent;
