"""
JARVIS Agent — Default Web Search Skill
Enhanced background web search using Tavily, Firecrawl, SearXNG, and DuckDuckGo.
"""

import asyncio
import httpx
from bs4 import BeautifulSoup
try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS
from tavily import TavilyClient
from firecrawl import FirecrawlApp
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
import config

log = get_logger(__name__)

class DefaultWebSearchSkill(BaseSkill):
    """
    Fast, background "Super Search" skill.
    Uses a tiered approach: Tavily -> SearXNG -> DuckDuckGo.
    Uses Firecrawl for high-quality page scraping.
    """

    def __init__(self):
        self.tavily = TavilyClient(api_key=config.TAVILY_API_KEY) if config.TAVILY_API_KEY else None
        self.firecrawl = FirecrawlApp(api_key=config.FIRECRAWL_API_KEY) if config.FIRECRAWL_API_KEY else None

    @property
    def name(self) -> str:
        return "default_web_search"

    @property
    def description(self) -> str:
        return "Highly efficient background web search and content extraction. This is your PRIMARY tool for all information gathering, live scores, real-time news, and fact-checking. It is extremely fast and reliable."

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": "Background 'Super Search': retrieves high-quality facts, live scores, current events, and deep-scraped content. Use this first for any question.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["search", "visit"],
                            "description": "The search action. 'search' for curated snippets/links, 'visit' for deep markdown extraction of a page.",
                        },
                        "query": {
                            "type": "string",
                            "description": "The search query or URL to visit.",
                        },
                        "num_results": {
                            "type": "integer",
                            "description": "Number of results (default 5).",
                            "default": 5
                        },
                        "search_depth": {
                            "type": "string",
                            "enum": ["basic", "advanced"],
                            "description": "Tavily search depth (basic is faster, advanced is more thorough).",
                            "default": "basic"
                        }
                    },
                    "required": ["action", "query"],
                },
            },
        }

    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        action = kwargs.get("action", "search")
        query = kwargs.get("query", "")
        num_results = kwargs.get("num_results", 5)
        search_depth = kwargs.get("search_depth", "basic")

        if not query:
            return SkillResult(success=False, data="", error="Query or URL is required.")

        try:
            if action == "search":
                return await self._search(query, num_results, search_depth, progress_callback)
            elif action == "visit":
                return await self._visit(query, progress_callback)
            else:
                return SkillResult(success=False, data="", error=f"Unknown action: {action}")
        except Exception as e:
            log.error(f"Super Search error: {e}")
            return SkillResult(success=False, data="", error=str(e))

    async def _search(self, query: str, num_results: int, search_depth: str, progress_callback=None) -> SkillResult:
        # 1. Try Tavily (Primary)
        if self.tavily:
            if progress_callback: await progress_callback(f"Performing AI-optimized search via Tavily: {query}")
            try:
                # Tavily search is synchronous in the SDK, so we run in thread
                response = await asyncio.to_thread(
                    self.tavily.search, 
                    query=query, 
                    search_depth=search_depth, 
                    max_results=num_results
                )
                
                if response and response.get('results'):
                    formatted = []
                    for i, r in enumerate(response['results']):
                        formatted.append(f"{i+1}. {r.get('title')}\nLink: {r.get('url')}\nContent: {r.get('content')}\n")
                    return SkillResult(success=True, data="### Tavily Search Results\n\n" + "\n".join(formatted))
            except Exception as e:
                log.warning(f"Tavily search failed, falling back: {e}")

        # 2. Try SearXNG (Secondary)
        if config.SEARXNG_URL:
            if progress_callback: await progress_callback(f"Falling back to SearXNG: {query}")
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    params = {"q": query, "format": "json", "number_of_results": num_results}
                    resp = await client.get(config.SEARXNG_URL, params=params)
                    resp.raise_for_status()
                    data = resp.json()
                    results = data.get('results', [])
                    if results:
                        formatted = []
                        for i, r in enumerate(results[:num_results]):
                            formatted.append(f"{i+1}. {r.get('title')}\nLink: {r.get('url')}\nSnippet: {r.get('content')}\n")
                        return SkillResult(success=True, data="### SearXNG Search Results\n\n" + "\n".join(formatted))
            except Exception as e:
                log.warning(f"SearXNG failed, falling back: {e}")

        # 3. Final Fallback: DuckDuckGo
        if progress_callback: await progress_callback(f"Final fallback to DuckDuckGo: {query}")
        try:
            with DDGS() as ddgs:
                results = list(ddgs.text(query, max_results=num_results))
            if results:
                formatted = [f"{i+1}. {r['title']}\nLink: {r['href']}\nSnippet: {r['body']}\n" for i, r in enumerate(results)]
                return SkillResult(success=True, data="### DuckDuckGo Search Results\n\n" + "\n".join(formatted))
        except Exception as e:
            return SkillResult(success=False, data="", error=f"All search providers failed. Last error: {str(e)}")

    async def _visit(self, url: str, progress_callback=None) -> SkillResult:
        if not url.startswith("http"): url = "https://" + url

        # 1. Try Firecrawl (Deep Scrape)
        if self.firecrawl:
            if progress_callback: await progress_callback(f"Deep scraping via Firecrawl: {url}")
            try:
                # Firecrawl SDK is synchronous, run in thread
                scrape_result = await asyncio.to_thread(self.firecrawl.scrape, url)
                markdown_content = getattr(scrape_result, 'markdown', None)
                if scrape_result and markdown_content:
                    return SkillResult(success=True, data=f"### Firecrawl Markdown Content ({url})\n\n{markdown_content[:8000]}")
            except Exception as e:
                log.warning(f"Firecrawl scrape failed, falling back: {e}")

        # 2. Fallback to BeautifulSoup
        if progress_callback: await progress_callback(f"Falling back to basic scrape: {url}")
        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}
                response = await client.get(url, headers=headers)
                response.raise_for_status()
            
            soup = BeautifulSoup(response.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header"]): tag.decompose()
            text = "\n".join([l.strip() for l in soup.get_text(separator="\n").splitlines() if l.strip()])
            return SkillResult(success=True, data=f"### Basic Scrape Content ({url})\n\n{text[:8000]}")
        except Exception as e:
            return SkillResult(success=False, data="", error=f"Scrape failed: {str(e)}")
