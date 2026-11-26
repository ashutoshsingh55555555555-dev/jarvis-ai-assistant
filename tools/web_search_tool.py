"""Web search tool providing safe external internet querying with untrusted data wrapping and multi-provider support."""

from __future__ import annotations
import time
import urllib.parse
from typing import Dict, Any, List, Optional, Tuple
import httpx
import bs4
from tools.base_tool import BaseTool, ToolResult
from config.settings import get_settings
from security.emergency_stop import get_emergency_stop
from security.secret_manager import SecretManager


class WebSearchTool(BaseTool):
    """Tool for searching the web and retrieving summarized external results with trust boundaries."""

    name = "web_search"
    description = "Searches the web for current information, documentation, news, or answers."
    input_schema = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "The search query keywords"
            },
            "num_results": {
                "type": "integer",
                "description": "Number of results to retrieve (default: 5, max: 10)",
                "default": 5
            }
        },
        "required": ["query"]
    }
    requires_confirmation = False

    # Trusted domains prioritized for technical queries and official documentation
    TRUSTED_DOMAINS = [
        "python.org", "docs.python.org", "pypi.org", "github.com",
        "microsoft.com", "developer.mozilla.org", "stackoverflow.com",
        "wikipedia.org", "w3schools.com", "geeksforgeeks.org",
        "reuters.com", "apnews.com", "bbc.com", "nature.com"
    ]

    # In-memory TTL Cache: {normalized_query: (timestamp, items)}
    _cache: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}

    def __init__(self):
        super().__init__()
        self.settings = get_settings()
        from core.safety import get_safety_defense
        self.safety = get_safety_defense()
        self.secret_manager = SecretManager.get_instance()

    @classmethod
    def clear_cache(cls) -> None:
        """Clears the in-memory web search TTL cache."""
        cls._cache.clear()

    def execute(self, **kwargs) -> ToolResult:
        raw_query = kwargs.get("query", "").strip()
        num_results = kwargs.get("num_results", self.settings.web_search_max_results)

        # 1. Validation of empty query
        if not raw_query:
            return ToolResult(success=False, error="Search query cannot be empty.")

        # 2. Emergency Stop check
        if get_emergency_stop().is_triggered():
            return ToolResult(success=False, error="Web search halted: Emergency Stop is currently active.")

        # 3. Privacy Mode check
        if self.settings.privacy_mode:
            return ToolResult(success=False, error="Web search is blocked: Privacy Mode is currently enabled in settings.")

        # 4. Secret redaction on search query (prevents leaking secrets to search engines)
        redacted_query = self.secret_manager.redact(raw_query)
        if redacted_query != raw_query:
            self._audit.warning("Sensitive credentials or secrets were redacted from search query before transmission.")
        query = redacted_query

        # Enforce result limits
        try:
            num_results = max(1, min(10, int(num_results)))
        except (ValueError, TypeError):
            num_results = 5

        # 5. In-Memory TTL Cache Check
        cache_key = query.lower().strip()
        cache_ttl = self.settings.web_search_cache_ttl_sec
        now = time.time()
        if cache_key in self._cache:
            cached_time, cached_items = self._cache[cache_key]
            if (now - cached_time) < cache_ttl and cached_items:
                self._audit.debug(f"Serving cached web search results for '{query}' (TTL: {int(cache_ttl - (now - cached_time))}s remaining)")
                return self._format_tool_result(query, cached_items[:num_results], is_cached=True)

        # 6. Provider Verification & Dispatch
        provider = (self.settings.web_search_provider or "duckduckgo").lower().strip()

        if provider in ["none", "disabled", "off"]:
            return ToolResult(
                success=False,
                error="Web search is currently disabled in settings (WEB_SEARCH_PROVIDER='none'). Set WEB_SEARCH_PROVIDER='duckduckgo' or provide an API key in your .env file to enable web search."
            )

        api_key = (self.settings.web_search_api_key or "").strip()
        timeout = float(self.settings.web_search_timeout_sec or 6.0)

        try:
            if provider == "duckduckgo":
                items = self._search_duckduckgo(query, max_results=num_results, timeout=timeout)
            elif provider == "tavily":
                if not api_key:
                    return ToolResult(
                        success=False,
                        error="Web search provider 'tavily' requires an API key. Please set 'WEB_SEARCH_API_KEY' or 'TAVILY_API_KEY' in your .env file, or switch WEB_SEARCH_PROVIDER='duckduckgo' for instant search without an API key."
                    )
                items = self._search_tavily(query, api_key=api_key, max_results=num_results, timeout=timeout)
            elif provider == "serpapi":
                if not api_key:
                    return ToolResult(
                        success=False,
                        error="Web search provider 'serpapi' requires an API key. Please set 'WEB_SEARCH_API_KEY' or 'SERPAPI_API_KEY' in your .env file, or switch WEB_SEARCH_PROVIDER='duckduckgo' for instant search without an API key."
                    )
                items = self._search_serpapi(query, api_key=api_key, max_results=num_results, timeout=timeout)
            elif provider == "brave":
                if not api_key:
                    return ToolResult(
                        success=False,
                        error="Web search provider 'brave' requires an API key. Please set 'WEB_SEARCH_API_KEY' or 'BRAVE_API_KEY' in your .env file, or switch WEB_SEARCH_PROVIDER='duckduckgo' for instant search without an API key."
                    )
                items = self._search_brave(query, api_key=api_key, max_results=num_results, timeout=timeout)
            else:
                return ToolResult(
                    success=False,
                    error=f"Unsupported web search provider '{provider}'. Supported options: 'duckduckgo', 'tavily', 'serpapi', 'brave', or 'none'."
                )

        except httpx.TimeoutException:
            self._audit.error(f"Web search timed out after {timeout}s for query: '{query}'")
            return ToolResult(
                success=False,
                error=f"Web search request timed out after {timeout:.1f}s. Please verify your internet connectivity or try again."
            )
        except httpx.HTTPStatusError as e:
            self._audit.error(f"Web search HTTP error {e.response.status_code} from provider '{provider}': {e}")
            return ToolResult(
                success=False,
                error=f"Search service '{provider}' returned HTTP error {e.response.status_code}."
            )
        except httpx.RequestError as e:
            self._audit.error(f"Web search network connection error ({provider}): {e}")
            return ToolResult(
                success=False,
                error=f"Network error while connecting to search service '{provider}': {str(e)}"
            )
        except Exception as e:
            self._audit.error(f"Web search failed unexpectedly: {e}")
            return ToolResult(
                success=False,
                error=f"Web search encountered an unexpected error: {str(e)}"
            )

        # 7. Post-process: Trust-based domain ranking
        items = self._prioritize_trusted_sources(query, items)

        # 8. Store in cache if results returned
        if items:
            self._cache[cache_key] = (now, items)

        return self._format_tool_result(query, items[:num_results], is_cached=False)

    def _format_tool_result(self, query: str, items: List[Dict[str, Any]], is_cached: bool = False) -> ToolResult:
        """Formats search items into structured output with security wrapping."""
        if not items:
            return ToolResult(
                success=True,
                data=f"No reliable search results were found for the query: '{query}'.",
                metadata={"query": query, "count": 0, "items": [], "cached": is_cached}
            )

        formatted_lines = []
        for idx, item in enumerate(items, 1):
            title = self.secret_manager.redact(item.get("title", "Untitled"))
            url = self.secret_manager.redact(item.get("url", ""))
            raw_snippet = item.get("snippet", "")
            domain = item.get("source_domain", "")
            date_str = f" | Date: {item['date']}" if item.get("date") else ""

            # Check for indirect prompt injection in snippet
            is_suspicious, reason = self.safety.inspect_for_injection(raw_snippet, source=f"web_result:{url}")
            if is_suspicious:
                self._audit.warning(f"Sanitized potential indirect prompt injection in search snippet from {url}: {reason}")
                safe_snippet = "[External snippet neutralized by safety defense]"
            else:
                safe_snippet = self.secret_manager.redact(raw_snippet)

            item["snippet"] = safe_snippet
            item["title"] = title
            item["url"] = url

            domain_part = f"Source: {domain} | " if domain else ""
            formatted_lines.append(
                f"{idx}. {title}\n"
                f"   {domain_part}URL: {url}{date_str}\n"
                f"   Snippet: {safe_snippet}"
            )

        raw_summary = "\n\n".join(formatted_lines)
        if is_cached:
            raw_summary = f"[Served from in-memory cache]\n\n" + raw_summary

        # Wrap untrusted web content in security container
        safe_wrapped = self.safety.wrap_untrusted_content(raw_summary, source_name=f"web_search:{query}")

        return ToolResult(
            success=True,
            data=safe_wrapped,
            metadata={
                "query": query,
                "count": len(items),
                "items": items,
                "cached": is_cached,
                "provider": self.settings.web_search_provider
            }
        )

    def _prioritize_trusted_sources(self, query: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Boosts official documentation and trusted sources for technical queries."""
        q_lower = query.lower()
        is_technical = any(tok in q_lower for tok in [
            "python", "code", "error", "exception", "docs", "documentation",
            "api", "function", "library", "bug", "release", "version", "install"
        ])

        if not is_technical or not items:
            return items

        def _score(item: Dict[str, Any]) -> int:
            domain = item.get("source_domain", "").lower()
            url = item.get("url", "").lower()
            score = 0
            for td in self.TRUSTED_DOMAINS:
                if td in domain or td in url:
                    score += 10
                    break
            # Extra boost for python official docs if python in query
            if "python" in q_lower and ("python.org" in domain or "docs.python.org" in domain):
                score += 15
            return score

        # Stable sort preserving relative order among equal scores
        return sorted(items, key=_score, reverse=True)

    def _extract_domain(self, url: str) -> str:
        """Extracts readable domain name from a URL."""
        if not url:
            return ""
        try:
            parsed = urllib.parse.urlparse(url)
            netloc = parsed.netloc.lower()
            if netloc.startswith("www."):
                netloc = netloc[4:]
            return netloc
        except Exception:
            return ""

    def _clean_url(self, raw_url: str) -> str:
        """Cleans and unquotes search result URLs."""
        if not raw_url:
            return ""
        # Check DuckDuckGo redirect wrapper (e.g. /l/?uddg=https%3A%2F%2F...)
        if "uddg=" in raw_url:
            try:
                parsed = urllib.parse.urlparse(raw_url)
                qs = urllib.parse.parse_qs(parsed.query)
                if "uddg" in qs and qs["uddg"]:
                    return urllib.parse.unquote(qs["uddg"][0])
            except Exception:
                pass
        if raw_url.startswith("//"):
            return "https:" + raw_url
        return raw_url.strip()

    # --- Provider Implementations ---

    def _search_duckduckgo(self, query: str, max_results: int = 5, timeout: float = 6.0) -> List[Dict[str, Any]]:
        """
        Executes DuckDuckGo search:
        1. Checks Instant Answer API for direct abstracts / definitions
        2. Queries HTML endpoint for full organic results
        """
        results: List[Dict[str, Any]] = []
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        }

        # 1. Try DuckDuckGo Instant Answer API
        try:
            encoded = urllib.parse.quote_plus(query)
            api_url = f"https://api.duckduckgo.com/?q={encoded}&format=json&no_html=1&skip_disambig=1"
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(api_url, headers={"User-Agent": headers["User-Agent"]})
                if resp.status_code == 200:
                    data = resp.json()
                    abstract = data.get("AbstractText", "").strip()
                    abstract_url = data.get("AbstractURL", "").strip()
                    heading = data.get("Heading", "").strip()
                    if abstract and abstract_url:
                        results.append({
                            "title": heading or query,
                            "url": self._clean_url(abstract_url),
                            "snippet": abstract,
                            "source_domain": self._extract_domain(abstract_url),
                            "date": None
                        })

                    for topic in data.get("RelatedTopics", []):
                        if len(results) >= max_results:
                            break
                        if isinstance(topic, dict) and "Text" in topic and "FirstURL" in topic:
                            text = topic.get("Text", "").strip()
                            t_url = topic.get("FirstURL", "").strip()
                            if text and t_url:
                                results.append({
                                    "title": text[:70] + "..." if len(text) > 70 else text,
                                    "url": self._clean_url(t_url),
                                    "snippet": text,
                                    "source_domain": self._extract_domain(t_url),
                                    "date": None
                                })
        except Exception as e:
            self._audit.debug(f"DuckDuckGo Instant Answer API note: {e}")

        # 2. If results are fewer than requested, query DuckDuckGo HTML endpoint
        if len(results) < max_results:
            try:
                html_url = "https://html.duckduckgo.com/html/"
                with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                    resp = client.post(html_url, data={"q": query}, headers=headers)
                    if resp.status_code == 200:
                        soup = bs4.BeautifulSoup(resp.text, "html.parser")
                        rows = soup.select(".result")
                        for row in rows:
                            if len(results) >= max_results:
                                break
                            a_tag = row.select_one(".result__a")
                            snippet_tag = row.select_one(".result__snippet")
                            if a_tag and a_tag.get("href"):
                                raw_url = a_tag["href"]
                                clean_url = self._clean_url(raw_url)
                                title = a_tag.get_text(strip=True)
                                snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""

                                if clean_url and not any(r["url"] == clean_url for r in results):
                                    results.append({
                                        "title": title or clean_url,
                                        "url": clean_url,
                                        "snippet": snippet or "No snippet available.",
                                        "source_domain": self._extract_domain(clean_url),
                                        "date": None
                                    })
            except Exception as e:
                self._audit.debug(f"DuckDuckGo HTML endpoint note: {e}")

        return results

    def _search_tavily(self, query: str, api_key: str, max_results: int = 5, timeout: float = 6.0) -> List[Dict[str, Any]]:
        """Queries the official Tavily Search API."""
        url = "https://api.tavily.com/search"
        payload = {
            "api_key": api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
            "include_answer": False
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()

        results: List[Dict[str, Any]] = []
        for item in data.get("results", []):
            item_url = item.get("url", "")
            results.append({
                "title": item.get("title", ""),
                "url": self._clean_url(item_url),
                "snippet": item.get("content", ""),
                "source_domain": self._extract_domain(item_url),
                "date": item.get("published_date")
            })
        return results

    def _search_serpapi(self, query: str, api_key: str, max_results: int = 5, timeout: float = 6.0) -> List[Dict[str, Any]]:
        """Queries SerpAPI endpoint."""
        url = "https://serpapi.com/search.json"
        params = {
            "q": query,
            "api_key": api_key,
            "num": max_results,
            "engine": "google"
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()

        results: List[Dict[str, Any]] = []
        for item in data.get("organic_results", []):
            item_url = item.get("link", "")
            results.append({
                "title": item.get("title", ""),
                "url": self._clean_url(item_url),
                "snippet": item.get("snippet", ""),
                "source_domain": self._extract_domain(item_url),
                "date": item.get("date")
            })
        return results

    def _search_brave(self, query: str, api_key: str, max_results: int = 5, timeout: float = 6.0) -> List[Dict[str, Any]]:
        """Queries Brave Search API."""
        url = "https://api.search.brave.com/res/v1/web/search"
        headers = {"X-Subscription-Token": api_key}
        params = {"q": query, "count": max_results}
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        results: List[Dict[str, Any]] = []
        for item in data.get("web", {}).get("results", []):
            item_url = item.get("url", "")
            results.append({
                "title": item.get("title", ""),
                "url": self._clean_url(item_url),
                "snippet": item.get("description", ""),
                "source_domain": self._extract_domain(item_url),
                "date": item.get("age")
            })
        return results
