"""Web search for Rika (DuckDuckGo through the `ddgs` package, no account needed).
Rika's model decides by itself when a question needs the web."""
import datetime
from urllib.parse import urlparse

import config

TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Search the web for current or recent information: news, weather, sports, prices, "
            "release dates, or anything you are unsure about or that may have changed. "
            "Do not use it for casual chat, the user's own documents, or well-known stable facts."
        ),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "short search query"}},
            "required": ["query"],
        },
    },
}

WEB_HINT = (
    " You can look things up online with the web_search tool when a question needs current "
    "or uncertain information. When you use search results, say which website they came from."
)


def _site(url):
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def web_search(query, notify=print):
    query = (query or "").strip()
    if not query:
        return "No search query was given."
    notify(f"(searching the web: {query})")
    try:
        from ddgs import DDGS

        results = DDGS(timeout=config.WEB_TIMEOUT).text(query, max_results=config.WEB_RESULTS)
    except Exception as err:
        notify("(web search failed - no internet?)")
        return f"The web search failed ({str(err)[:120]}). Tell the user you could not reach the internet."
    if not results:
        notify("(no web results)")
        return "The web search found nothing. Tell the user, and answer only if you are sure."
    sites = []
    for r in results:
        site = _site(r.get("href", ""))
        if site and site not in sites:
            sites.append(site)
    notify(f"(read: {', '.join(sites)})")
    lines = [f"Web results for '{query}' (today is {datetime.date.today():%d %B %Y}):"]
    for n, r in enumerate(results, 1):
        lines.append(f"[{n}] {r.get('title', '')} ({_site(r.get('href', ''))}): {r.get('body', '')[:400]}")
    return "\n".join(lines)


def run_tool(name, args, notify=print):
    if name == "web_search":
        return web_search((args or {}).get("query"), notify)
    return f"Unknown tool: {name}"
