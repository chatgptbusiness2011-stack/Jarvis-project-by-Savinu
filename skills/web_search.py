"""
JARVIS Agent — Web Search Skill
Fast interactive browser automation using user's Chrome.

Architecture (modeled on browser-use / Comet-style agents):
  - Every action returns an indexed map of interactive elements
    ("[12] <button> Sign in") so the LLM clicks by index — no selector
    guessing, no timeout cascades.
  - Popups are closed with a single JS evaluate, not N locator queries.
  - No artificial "human-like" sleeps; waits are event-driven with short caps.
  - Visible agent presence: a blue glow frames the page and a dedicated
    JARVIS cursor physically moves to each target before the real mouse
    click lands at those coordinates.
"""

import asyncio
import os
from typing import List, Optional
from playwright.async_api import async_playwright, Page
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
import config

log = get_logger(__name__)

# Injected into every document. Provides:
#   window.__jarvisIndex()        -> tag interactive elements, return compact list
#   window.__jarvisMoveCursor(x,y)-> glide the visual cursor
#   window.__jarvisClickFx(x,y)   -> click ripple effect
#   window.__jarvisClosePopups()  -> one-shot cookie/consent dismissal
JARVIS_UI_SCRIPT = r"""
(() => {
  if (window.__jarvisInstalled) return;
  window.__jarvisInstalled = true;

  const install = () => {
    if (!document.documentElement) { setTimeout(install, 30); return; }
    if (document.getElementById('__jarvis_glow')) return;

    const style = document.createElement('style');
    style.id = '__jarvis_style';
    style.textContent = `
      #__jarvis_glow{position:fixed;inset:0;pointer-events:none;z-index:2147483645;
        animation:__jarvisPulse 2.4s ease-in-out infinite;}
      @keyframes __jarvisPulse{
        0%,100%{box-shadow:inset 0 0 70px 14px rgba(0,150,255,.55),inset 0 0 140px 34px rgba(0,80,255,.2)}
        50%{box-shadow:inset 0 0 110px 28px rgba(0,180,255,.75),inset 0 0 190px 55px rgba(0,110,255,.3)}}
      #__jarvis_cursor{position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;
        transition:transform .16s cubic-bezier(.2,.7,.3,1);transform:translate(-200px,-200px);
        filter:drop-shadow(0 0 6px rgba(0,160,255,.8));}
      .__jarvis_ripple{position:fixed;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;
        border:2px solid rgba(0,170,255,.95);background:rgba(0,150,255,.18);
        z-index:2147483646;pointer-events:none;animation:__jarvisRipple .4s ease-out forwards;}
      @keyframes __jarvisRipple{from{transform:scale(.35);opacity:1}to{transform:scale(1.7);opacity:0}}
    `;
    document.documentElement.appendChild(style);

    const glow = document.createElement('div');
    glow.id = '__jarvis_glow';
    document.documentElement.appendChild(glow);

    const cur = document.createElement('div');
    cur.id = '__jarvis_cursor';
    cur.innerHTML = `<svg width="24" height="24" viewBox="0 0 24 24">
      <path d="M4 2 L4 19 L8.5 15.2 L11.5 21.5 L14 20.3 L11 14 L17 14 Z"
        fill="#eaf6ff" stroke="#00a6ff" stroke-width="1.4" stroke-linejoin="round"/></svg>`;
    document.documentElement.appendChild(cur);

    window.__jarvisMoveCursor = (x, y) => {
      cur.style.transform = `translate(${x - 3}px, ${y - 2}px)`;
    };
    window.__jarvisClickFx = (x, y) => {
      const r = document.createElement('div');
      r.className = '__jarvis_ripple';
      r.style.left = x + 'px'; r.style.top = y + 'px';
      document.documentElement.appendChild(r);
      setTimeout(() => r.remove(), 450);
    };
  };
  install();
  document.addEventListener('DOMContentLoaded', install);

  window.__jarvisClosePopups = () => {
    const labels = ['accept all','accept','agree','i agree','got it','ok','allow all',
                    'accept cookies','accept all cookies','close','no thanks','reject all'];
    const nodes = document.querySelectorAll(
      'button,[role="button"],input[type="button"],input[type="submit"]');
    for (const b of nodes) {
      const t = (b.innerText || b.value || b.getAttribute('aria-label') || '')
        .trim().toLowerCase();
      if (t && labels.includes(t) && b.offsetParent !== null) { b.click(); return t; }
    }
    return null;
  };

  window.__jarvisIndex = (max = 40) => {
    const seen = new Set();
    const out = [];
    const nodes = document.querySelectorAll(
      'a[href],button,input,select,textarea,[role="button"],[role="link"],' +
      '[role="tab"],[role="menuitem"],[role="checkbox"],[onclick],[contenteditable="true"]');
    let idx = 0;
    for (const el of nodes) {
      if (idx >= max) break;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) continue;
      if (r.bottom < 0 || r.top > innerHeight * 3) continue; // viewport + lookahead
      const st = getComputedStyle(el);
      if (st.visibility === 'hidden' || st.display === 'none') continue;
      let text = (el.innerText || el.value || el.placeholder ||
                  el.getAttribute('aria-label') || el.getAttribute('title') || '')
                  .trim().replace(/\s+/g, ' ').slice(0, 70);
      const tag = el.tagName.toLowerCase();
      if (!text && tag === 'a') text = (el.href || '').slice(0, 70);
      if (!text && !['input','select','textarea'].includes(tag)) continue;
      const key = tag + '|' + text;
      if (seen.has(key)) continue;
      seen.add(key);
      el.setAttribute('data-jarvis-index', String(idx));
      let desc = `[${idx}] <${tag}`;
      if (el.type && ['input'].includes(tag)) desc += ` type=${el.type}`;
      desc += `> ${text}`;
      if (tag === 'a' && el.href && !el.href.startsWith('javascript'))
        desc += ` (${el.href.slice(0, 90)})`;
      out.push(desc);
      idx++;
    }
    return out.join('\n');
  };
})();
"""


class WebSearchSkill(BaseSkill):
    """Skill to search the web and drive pages fast using user's Chrome."""

    def __init__(self):
        self._playwright = None
        self._browser = None
        self._context = None
        self._pages: List[Page] = []
        self._active_page: Optional[Page] = None

    @property
    def name(self) -> str:
        return "search_web"

    @property
    def description(self) -> str:
        return ("Interactive browser automation (fast, visible). Use if 'default_web_search' fails, "
                "if the user asks to 'show work'/'open browser', or for multi-step web interactions "
                "(logging in, filling forms). Click/type by ELEMENT INDEX from the returned element list.")

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": (
                    "Interactive Chrome automation. Every action returns page text plus a numbered "
                    "list of interactive elements like '[12] <button> Sign in'. To click or type, "
                    "pass that number as 'index' — this is instant and reliable. Selectors/text are "
                    "only a fallback. For plain fact lookups use 'default_web_search' instead."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["search", "navigate", "click", "type", "scroll", "read_page",
                                     "list_tabs", "switch_tab", "close_tab", "extract_content", "run_js"],
                            "description": "The browsing action to perform.",
                        },
                        "query": {"type": "string", "description": "Search query, URL, or element text."},
                        "url": {"type": "string", "description": "URL to navigate to."},
                        "index": {"type": "integer", "description": "Element index from the returned element list (preferred for click/type)."},
                        "selector": {"type": "string", "description": "CSS selector or visible text (fallback if no index)."},
                        "text": {"type": "string", "description": "Text to type into an input field."},
                        "submit": {"type": "boolean", "description": "Press Enter after typing (for search boxes/forms)."},
                        "num_results": {"type": "integer"},
                        "visual_confirmation": {
                            "type": "boolean",
                            "description": "True to also take a screenshot and analyze it (slow; rarely needed)."
                        }
                    },
                    "required": ["action"],
                },
            },
        }

    # ------------------------------------------------------------------ setup

    async def _launch_chrome_via_windows(self):
        """Launch user's installed Chrome with their profile."""
        log.info("=== Launching user's Chrome with profile ===")
        if not self._playwright:
            self._playwright = await async_playwright().start()

        chrome_path = None
        for path in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                     r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"):
            if os.path.exists(path):
                chrome_path = path
                break
        if not chrome_path:
            raise Exception("Chrome executable not found")

        user_data_dir = os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\User Data\Default")
        launch_kwargs = dict(
            headless=False,
            executable_path=chrome_path,
            viewport={'width': 1280, 'height': 800},
            ignore_https_errors=True,
            args=["--disable-blink-features=AutomationControlled", "--disable-infobars"],
        )
        try:
            self._context = await self._playwright.chromium.launch_persistent_context(
                user_data_dir, **launch_kwargs)
        except Exception as profile_err:
            log.warning(f"Default profile busy ({profile_err}); using temporary profile")
            self._context = await self._playwright.chromium.launch_persistent_context(
                "", **launch_kwargs)

        await self._context.add_init_script(JARVIS_UI_SCRIPT)
        self._context.on("page", self._handle_new_page)
        for p in self._context.pages:
            self._handle_new_page(p)
        log.info("=== Browser launched ===")

    async def _ensure_browser(self):
        if not self._playwright or not self._context:
            await self._launch_chrome_via_windows()
        if not self._active_page or self._active_page.is_closed():
            if self._context.pages:
                self._active_page = self._context.pages[0]
            else:
                self._active_page = await self._context.new_page()

    def _handle_new_page(self, page: Page):
        if page not in self._pages:
            self._pages.append(page)
        self._active_page = page
        page.on("close", lambda p: self._on_page_closed(p))

    def _on_page_closed(self, page: Page):
        if page in self._pages:
            self._pages.remove(page)
        if self._active_page == page:
            self._active_page = self._pages[-1] if self._pages else None

    # ------------------------------------------------------- page state helpers

    async def _ensure_ui(self):
        """Make sure glow/cursor exist (init script covers new docs; this covers pre-existing ones)."""
        try:
            await self._active_page.evaluate(JARVIS_UI_SCRIPT)
        except Exception:
            pass

    async def _settle(self, timeout_ms: int = 2500):
        """Wait briefly for the page to settle after an interaction — event-driven, capped."""
        try:
            await self._active_page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
        except Exception:
            pass
        try:
            await self._active_page.wait_for_load_state("networkidle", timeout=800)
        except Exception:
            pass

    async def _close_popups(self):
        """Dismiss cookie/consent banners in a single JS pass."""
        try:
            closed = await self._active_page.evaluate("window.__jarvisClosePopups && window.__jarvisClosePopups()")
            if closed:
                log.info(f"Closed popup: '{closed}'")
        except Exception:
            pass

    async def _page_state(self, include_text: bool = True) -> str:
        """Compact snapshot: URL, title, indexed interactive elements, text excerpt."""
        await self._ensure_ui()
        parts = [f"URL: {self._active_page.url}"]
        try:
            parts.append(f"Title: {await self._active_page.title()}")
        except Exception:
            pass
        try:
            elements = await self._active_page.evaluate("window.__jarvisIndex ? window.__jarvisIndex(40) : ''")
            if elements:
                parts.append(f"Interactive elements (click/type by index):\n{elements}")
        except Exception as e:
            log.warning(f"Element indexing failed: {e}")
        if include_text:
            try:
                text = await self._active_page.evaluate(
                    "() => (document.body.innerText || '').replace(/\\n{3,}/g,'\\n\\n').trim().slice(0, 2000)")
                if text:
                    parts.append(f"Page text (excerpt):\n{text}")
            except Exception:
                pass
        return "\n\n".join(parts)

    # -------------------------------------------------------- cursor & clicking

    async def _cursor_click_at(self, x: float, y: float):
        """Glide the JARVIS cursor to (x, y), then land a real mouse click there."""
        try:
            await self._active_page.evaluate(
                "([x,y]) => window.__jarvisMoveCursor && window.__jarvisMoveCursor(x,y)", [x, y])
        except Exception:
            pass
        await self._active_page.mouse.move(x, y, steps=6)
        await asyncio.sleep(0.17)  # matches cursor glide transition
        try:
            await self._active_page.evaluate(
                "([x,y]) => window.__jarvisClickFx && window.__jarvisClickFx(x,y)", [x, y])
        except Exception:
            pass
        await self._active_page.mouse.click(x, y)

    async def _click_locator(self, locator) -> bool:
        """Scroll a locator into view and click it via the visible cursor. True on success."""
        try:
            await locator.scroll_into_view_if_needed(timeout=1500)
            box = await locator.bounding_box()
            if box:
                await self._cursor_click_at(box["x"] + box["width"] / 2,
                                            box["y"] + box["height"] / 2)
                return True
            await locator.click(timeout=1500)
            return True
        except Exception:
            return False

    # ----------------------------------------------------------------- execute

    async def execute(self, **kwargs) -> SkillResult:
        action = kwargs.get("action", "search")
        query = kwargs.get("query", "")
        url = kwargs.get("url", "")
        index = kwargs.get("index")
        selector = kwargs.get("selector", "")
        text = kwargs.get("text", "")
        submit = kwargs.get("submit", False)
        num_results = kwargs.get("num_results", 5)
        visual_confirmation = kwargs.get("visual_confirmation", False)

        try:
            await self._ensure_browser()
            if not self._active_page:
                return SkillResult(success=False, data="", error="Could not get active page")
            await self._active_page.bring_to_front()
            await self._ensure_ui()

            if action == "search":
                result = await self._action_search(query, num_results)
            elif action == "navigate":
                result = await self._action_navigate(url or query)
            elif action == "click":
                result = await self._action_click(index, selector or query)
            elif action == "type":
                result = await self._action_type(index, selector or query, text, submit)
            elif action == "scroll":
                result = await self._action_scroll(kwargs.get("value", "down"))
            elif action == "read_page":
                result = SkillResult(success=True, data=await self._page_state())
            elif action == "list_tabs":
                result = await self._action_list_tabs()
            elif action == "switch_tab":
                result = await self._action_switch_tab(kwargs.get("value") or query)
            elif action == "close_tab":
                result = await self._action_close_tab()
            elif action == "extract_content":
                result = await self._action_extract_content()
            elif action == "run_js":
                result = await self._action_run_js(kwargs.get("script") or query)
            else:
                return SkillResult(success=False, data="", error=f"Unknown action: {action}")

            if visual_confirmation and result.success:
                from utils.vision import vision_service
                vision_data = await vision_service.capture_and_analyze(f"Browser_{action}")
                result.data += f"\n\n[Visual Confirmation]\n{vision_data.get('analysis', 'No analysis available.')}"
                result.metadata["has_screenshot"] = True
                result.metadata["screenshot_path"] = vision_data.get("path", "")

            return result

        except Exception as e:
            log.error(f"Browser error: {e}")
            return SkillResult(success=False, data="", error=str(e))

    # ----------------------------------------------------------------- actions

    async def _action_search(self, query, num_results) -> SkillResult:
        search_url = f"https://www.google.com/search?q={query}"
        log.info(f"=== Searching: {search_url} ===")
        await self._active_page.goto(search_url, wait_until="domcontentloaded")
        await self._close_popups()

        try:
            results = await self._active_page.evaluate("""(num) => {
                let output = [];
                document.querySelectorAll('div.g').forEach((el, index) => {
                    if (index < num) {
                        let titleEl = el.querySelector('h3');
                        let linkEl = el.querySelector('a');
                        let snippetEl = el.querySelector('div[style*="-webkit-line-clamp"]') ||
                                        el.querySelector('.VwiC3b');
                        if (titleEl && linkEl) {
                            output.push((index+1) + ". " + titleEl.innerText +
                                "\\nLink: " + linkEl.href +
                                (snippetEl ? "\\nSnippet: " + snippetEl.innerText : ""));
                        }
                    }
                });
                return output.join("\\n\\n");
            }""", num_results)
        except Exception as e:
            log.warning(f"Snippet extraction failed: {e}")
            results = ""

        state = await self._page_state(include_text=not results)
        header = f"Searched for '{query}'."
        if results:
            return SkillResult(success=True, data=f"{header}\n\nTop Results:\n{results}\n\n{state}")
        return SkillResult(success=True, data=f"{header}\n\n{state}")

    async def _action_navigate(self, url) -> SkillResult:
        if not url.startswith("http"):
            url = "https://" + url
        await self._active_page.goto(url, wait_until="domcontentloaded")
        await self._close_popups()
        return SkillResult(success=True, data=f"Navigated to {url}.\n\n{await self._page_state()}")

    async def _action_click(self, index, selector) -> SkillResult:
        """Click by element index (fast path) or selector/text fallback."""
        target_desc = f"[{index}]" if index is not None else selector

        # 1. Index fast path — element was tagged during the last state snapshot.
        if index is not None:
            loc = self._active_page.locator(f'[data-jarvis-index="{index}"]').first
            if await self._click_locator(loc):
                await self._settle()
                await self._close_popups()
                return SkillResult(success=True,
                                   data=f"Clicked element {target_desc}.\n\n{await self._page_state()}")
            # Index may be stale after a page change — fall through to selector attempts.
            log.info(f"Index {index} stale; falling back to selector/text")

        if not selector and index is None:
            return SkillResult(success=False, data="", error="Provide an element 'index' or a 'selector'.")

        # 2. Selector / text fallbacks — short timeouts, no cascade of long waits.
        candidates = []
        if selector:
            candidates = [
                self._active_page.locator(selector).first,
                self._active_page.get_by_role("button", name=selector).first,
                self._active_page.get_by_role("link", name=selector).first,
                self._active_page.get_by_text(selector, exact=False).first,
                self._active_page.locator(f"[aria-label*='{selector}']").first,
            ]
        for loc in candidates:
            try:
                if await loc.count() == 0:
                    continue
            except Exception:
                continue
            if await self._click_locator(loc):
                await self._settle()
                await self._close_popups()
                return SkillResult(success=True,
                                   data=f"Clicked '{selector}'.\n\n{await self._page_state()}")

        # 3. Last resort: JS click by matching text.
        try:
            hit = await self._active_page.evaluate("""(sel) => {
                const s = sel.toLowerCase();
                const el = Array.from(document.querySelectorAll('a,button,[role=button],input'))
                    .find(e => ((e.innerText || e.value || '').trim().toLowerCase() === s) && e.offsetParent);
                if (el) { el.click(); return true; }
                return false;
            }""", selector)
            if hit:
                await self._settle()
                await self._close_popups()
                return SkillResult(success=True,
                                   data=f"Clicked '{selector}' (JS).\n\n{await self._page_state()}")
        except Exception:
            pass

        return SkillResult(success=False, data="",
                           error=f"Could not click '{target_desc}'. Use 'read_page' to get fresh element indexes.")

    async def _action_type(self, index, selector, text, submit) -> SkillResult:
        """Type into a field located by index (fast path) or selector."""
        loc = None
        if index is not None:
            loc = self._active_page.locator(f'[data-jarvis-index="{index}"]').first
            try:
                if await loc.count() == 0:
                    loc = None
            except Exception:
                loc = None
        if loc is None and selector:
            for cand in (self._active_page.locator(selector).first,
                         self._active_page.get_by_placeholder(selector).first,
                         self._active_page.get_by_label(selector).first):
                try:
                    if await cand.count() > 0:
                        loc = cand
                        break
                except Exception:
                    continue
        if loc is None:
            return SkillResult(success=False, data="",
                               error="Field not found. Use 'read_page' and pass the input's index.")

        try:
            await loc.scroll_into_view_if_needed(timeout=1500)
            box = await loc.bounding_box()
            if box:
                await self._cursor_click_at(box["x"] + box["width"] / 2,
                                            box["y"] + box["height"] / 2)
            await loc.fill(text, timeout=2500)
            if submit:
                await loc.press("Enter")
                await self._settle()
                await self._close_popups()
                return SkillResult(success=True,
                                   data=f"Typed and submitted.\n\n{await self._page_state()}")
            return SkillResult(success=True, data=f"Typed text into field.")
        except Exception as e:
            return SkillResult(success=False, data="", error=f"Typing failed: {e}")

    async def _action_scroll(self, direction) -> SkillResult:
        amount = 600 if direction == "down" else -600
        await self._active_page.evaluate(f"window.scrollBy(0, {amount})")
        return SkillResult(success=True, data=f"Scrolled {direction}.\n\n{await self._page_state(include_text=False)}")

    async def _action_list_tabs(self) -> SkillResult:
        tabs = [f"{i}: {p.url}" for i, p in enumerate(self._pages)]
        return SkillResult(success=True, data="\n".join(tabs) if tabs else "No open tabs.")

    async def _action_switch_tab(self, index_or_url) -> SkillResult:
        try:
            self._active_page = self._pages[int(index_or_url)]
        except (ValueError, IndexError):
            for p in self._pages:
                if index_or_url and index_or_url in p.url:
                    self._active_page = p
                    break
        await self._active_page.bring_to_front()
        return SkillResult(success=True, data=f"Switched to {self._active_page.url}")

    async def _action_close_tab(self) -> SkillResult:
        await self._active_page.close()
        return SkillResult(success=True, data="Tab closed")

    async def _action_extract_content(self) -> SkillResult:
        try:
            content = await self._active_page.evaluate(
                "() => (document.body.innerText || '').replace(/\\n{3,}/g,'\\n\\n').trim().slice(0, 3000)")
            return SkillResult(success=True, data=f"Page Content Snippet:\n{content}")
        except Exception as e:
            return SkillResult(success=False, data="", error=f"Failed to extract content: {str(e)}")

    async def _action_run_js(self, script: str) -> SkillResult:
        try:
            result = await self._active_page.evaluate(script)
            return SkillResult(success=True, data=str(result))
        except Exception as e:
            return SkillResult(success=False, data="", error=f"JS Execution failed: {str(e)}")

    async def cleanup(self):
        if self._context:
            try:
                await self._context.close()
            except Exception:
                pass
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
