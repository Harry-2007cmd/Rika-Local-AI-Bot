"""Web search for Rika.

Pipeline: search (Google first, other engines as fallback) -> remove blocked and
spammy sites -> score every result for authenticity (trusted-domain list) and
relevance (local embeddings) -> rank -> read the best pages -> give the model a
short, ranked, source-labelled summary. No account or API key is needed.

Note: Google's official search API is closed to new users, so Google results are
fetched through the `ddgs` package, which Google may occasionally block. That is why
the other engines are tried automatically when Google fails."""
import datetime
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import numpy as np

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
            "properties": {
                "query": {"type": "string", "description": "short, specific search query"},
                "freshness": {
                    "type": "string",
                    "enum": ["day", "week", "month", "year", "any"],
                    "description": "how recent the results must be; use day or week for news, weather and scores",
                },
            },
            "required": ["query"],
        },
    },
}

WEB_HINT = (
    " You can look things up online with the web_search tool when a question needs current "
    "or uncertain information. When you use search results, prefer the higher-ranked and trusted "
    "sources, say which website each fact came from, and say so if the sources disagree."
)

# ---------- authenticity ----------

# 1.0 = official / reference / established reputable source
TRUSTED = {
    "wikipedia.org", "britannica.com", "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk",
    "nature.com", "science.org", "sciencedirect.com", "arxiv.org", "who.int", "nasa.gov", "noaa.gov",
    "nih.gov", "ncbi.nlm.nih.gov", "cdc.gov", "nhs.uk", "mayoclinic.org", "imd.gov.in",
    "thehindu.com", "indianexpress.com", "ndtv.com", "hindustantimes.com", "timesofindia.indiatimes.com",
    "theguardian.com", "nytimes.com", "washingtonpost.com", "bloomberg.com", "ft.com", "economist.com",
    "espn.com", "espncricinfo.com", "cricbuzz.com", "python.org", "docs.python.org", "mozilla.org",
    "developer.mozilla.org", "learn.microsoft.com", "microsoft.com", "github.com", "stackoverflow.com",
    "ollama.com", "huggingface.co", "pytorch.org", "tensorflow.org", "scikit-learn.org", "numpy.org",
    "pandas.pydata.org", "w3.org", "ieee.org", "acm.org", "mit.edu", "stanford.edu",
}
TRUSTED_SUFFIXES = (".gov", ".gov.in", ".nic.in", ".edu", ".ac.in", ".ac.uk", ".edu.in", ".int", ".mil")

# weak sources: kept but ranked lower
WEAK = {
    "reddit.com": 0.4, "quora.com": 0.35, "medium.com": 0.45, "youtube.com": 0.4, "twitter.com": 0.3,
    "x.com": 0.3, "linkedin.com": 0.4, "wordpress.com": 0.35, "blogspot.com": 0.35, "tumblr.com": 0.3,
}
# never used
BLOCKED = {"pinterest.com", "facebook.com", "instagram.com", "tiktok.com", "vocal.media", "scribd.com"}
SPAM_TLDS = (".xyz", ".top", ".click", ".loan", ".work", ".gq", ".tk", ".ml", ".cf", ".buzz", ".icu")


def _host(url):
    host = urlparse(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def _matches(host, domains):
    return any(host == d or host.endswith("." + d) for d in domains)


def authenticity(url):
    """0..1 score for how much to trust a site, and a label."""
    host = _host(url)
    extra_trusted = set(getattr(config, "TRUSTED_DOMAINS", []))
    if _matches(host, extra_trusted) or _matches(host, TRUSTED) or host.endswith(TRUSTED_SUFFIXES):
        return 1.0, "trusted"
    for domain, score in WEAK.items():
        if _matches(host, {domain}):
            return score, "forum/social"
    if host.endswith(SPAM_TLDS):
        return 0.1, "low quality"
    return (0.6 if url.startswith("https") else 0.45), ""


def is_blocked(url):
    host = _host(url)
    return _matches(host, BLOCKED | set(getattr(config, "BLOCKED_DOMAINS", [])))


# ---------- relevance ----------

def _words(text):
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2}


def _keyword_relevance(query, texts):
    q = _words(query)
    return np.array([len(q & _words(t)) / max(len(q), 1) for t in texts])


def relevance(client, query, texts):
    """Cosine similarity between the query and each result (local embeddings),
    falling back to keyword overlap if the embedding model is unavailable."""
    try:
        resp = client.embed(model=config.EMBED_MODEL,
                            input=["search_query: " + query] + ["search_document: " + t for t in texts])
        v = np.asarray(resp["embeddings"], dtype=np.float32)
        v = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
        cos = v[1:] @ v[0]
        return np.clip((cos - 0.35) / 0.4, 0, 1)          # ~0.35 = unrelated, ~0.75 = on topic
    except Exception:
        return _keyword_relevance(query, texts)


# ---------- searching ----------

_TIMELIMIT = {"day": "d", "week": "w", "month": "m", "year": "y"}
_cache = {}


def fetch_results(query, freshness, errors):
    """Try each engine in turn (Google first). Returns (engine, results)."""
    from ddgs import DDGS

    deadline = time.time() + config.WEB_TOTAL_TIMEOUT
    for backend in config.WEB_BACKENDS:
        if time.time() > deadline:
            errors.append("out of time")
            break
        try:
            results = DDGS(timeout=config.WEB_TIMEOUT).text(
                query, max_results=config.WEB_FETCH, backend=backend, timelimit=_TIMELIMIT.get(freshness))
            if results:
                return backend, results
            errors.append(f"{backend}: no results")
        except Exception as err:
            errors.append(f"{backend}: {str(err).splitlines()[0][:70] if str(err) else type(err).__name__}")
    return None, []


def rank(client, query, results):
    """Filter and rank raw results. Returns a list of dicts, best first."""
    seen, items = set(), []
    for position, r in enumerate(results):
        url = r.get("href") or r.get("url") or ""
        key = (_host(url), (r.get("title") or "")[:40].lower())
        if not url or key in seen or is_blocked(url):
            continue
        seen.add(key)
        auth, label = authenticity(url)
        items.append({"url": url, "site": _host(url), "title": (r.get("title") or "").strip(),
                      "body": (r.get("body") or "").strip(), "auth": auth, "label": label,
                      "pos": 1 - position / max(len(results), 1)})
    if not items:
        return []
    rel = relevance(client, query, [f"{i['title']}. {i['body']}" for i in items])
    for item, r in zip(items, rel):
        item["rel"] = float(r)
        item["score"] = (config.WEB_W_RELEVANCE * item["rel"] + config.WEB_W_TRUST * item["auth"]
                         + config.WEB_W_ENGINE * item["pos"])
    # filter: drop low-quality or off-topic results while enough good ones remain
    good = [i for i in items if i["auth"] >= 0.3 and i["rel"] >= config.WEB_MIN_RELEVANCE]
    if len(good) >= 2:
        items = good
    items.sort(key=lambda i: i["score"], reverse=True)
    return items[:config.WEB_TOP]


def page_excerpt(url, query):
    """Download a page and return the few paragraphs that best match the query ('' on any problem)."""
    try:
        from bs4 import BeautifulSoup

        req = Request(url, headers={"User-Agent": "Mozilla/5.0 (Rika local assistant)"})
        with urlopen(req, timeout=config.WEB_PAGE_TIMEOUT) as resp:
            if "html" not in (resp.headers.get("Content-Type") or ""):
                return ""
            raw = resp.read(400_000)
        soup = BeautifulSoup(raw, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
            tag.decompose()
        paragraphs = [" ".join(p.get_text(" ").split()) for p in soup.find_all(["p", "li"])]
        paragraphs = [p for p in paragraphs if len(p) >= 60]
        if not paragraphs:
            return ""
        q = _words(query)
        scored = sorted(range(len(paragraphs)), key=lambda i: -len(q & _words(paragraphs[i])))
        chosen = sorted(scored[:3])
        return " ".join(paragraphs[i] for i in chosen)[:config.WEB_EXCERPT_CHARS]
    except Exception:
        return ""


def web_search(query, freshness="any", notify=print, client=None):
    query = (query or "").strip()
    if not query:
        return "No search query was given."
    freshness = freshness if freshness in _TIMELIMIT else "any"
    key = (query.lower(), freshness)
    cached = _cache.get(key)
    if cached and time.time() - cached[0] < config.WEB_CACHE_SECONDS:
        notify(f"(web search: using the result from a moment ago for '{query}')")
        return cached[1]

    notify(f"(searching the web: {query})")
    errors = []
    try:
        engine, results = fetch_results(query, freshness, errors)
    except Exception as err:                      # e.g. the ddgs package is missing
        notify(f"(web search failed: {err})")
        return f"The web search failed ({str(err)[:100]}). Tell the user you could not search the web."
    if not results:
        notify(f"(web search failed: {'; '.join(errors[:2]) or 'no results'})")
        return ("The web search returned nothing (no internet, or the search engines blocked the request). "
                "Tell the user you could not reach the web, and answer only if you are sure.")

    ranked = rank(client, query, results)
    if not ranked:
        notify("(no usable web results)")
        return "The web search found no trustworthy results. Tell the user, and answer only if you are sure."

    with ThreadPoolExecutor(max_workers=3) as pool:       # read the best pages in parallel
        excerpts = list(pool.map(lambda i: page_excerpt(i["url"], query),
                                 ranked[:config.WEB_READ_PAGES]))
    for item, text in zip(ranked, excerpts):
        item["excerpt"] = text

    shown = ", ".join(i["site"] + (" ★" if i["label"] == "trusted" else "") for i in ranked)
    notify(f"(ranked results from {engine}: {shown})")

    lines = [f"Web results for '{query}' (today is {datetime.date.today():%d %B %Y}). "
             "Ranked best first; 'trusted' marks official or established sources."]
    for n, i in enumerate(ranked, 1):
        tag = f" - {i['label']}" if i["label"] else ""
        lines.append(f"[{n}] {i['title']} ({i['site']}{tag}): {i['body'][:350]}")
        if i.get("excerpt"):
            lines.append(f"    From the page: {i['excerpt']}")
    lines.append("Answer from these results, prefer the top-ranked and trusted ones, name the websites, "
                 "and say if they disagree or do not answer the question.")
    text = "\n".join(lines)
    _cache[key] = (time.time(), text)
    return text


def run_tool(name, args, notify=print, client=None):
    if name == "web_search":
        args = args or {}
        return web_search(args.get("query"), args.get("freshness", "any"), notify, client)
    return f"Unknown tool: {name}"


# ---------- deciding when to search without waiting for the model ----------

_EXPLICIT = re.compile(
    r"^\s*(?:(?:hey |ok |okay )?(?:rika[, ]+)?)?(?:please |can you |could you )?"
    r"(?:google|search(?: the web| google| online| the internet)?(?: for| about)?|look up|find online|"
    r"find (?:me )?(?:info|information) (?:about|on))\s+(.+)$", re.I)
_FRESH_DAY = re.compile(r"\b(weather|score|scores|price of|stock price|right now|live|today'?s?|tonight)\b", re.I)
_FRESH_WEEK = re.compile(r"\b(latest|news|recent|current|currently|this week|newest|just (?:released|announced))\b", re.I)


def plan_search(text):
    """Return (query, freshness) if the message clearly needs a web search, else None.
    A small local model does not always call the search tool on its own, so obvious cases are handled here."""
    text = (text or "").strip()
    m = _EXPLICIT.match(text)
    if m:
        query = m.group(1).strip(" ?.")
    elif _FRESH_DAY.search(text) or _FRESH_WEEK.search(text):
        query = text.strip(" ?.")
    else:
        return None
    fresh = "day" if _FRESH_DAY.search(text) else "week" if _FRESH_WEEK.search(text) else "any"
    return query, fresh


# ---------- self-test (/web test) ----------

def diagnose(client=None, notify=print):
    """Try every engine and report which ones work. Used by /web test."""
    try:
        from ddgs import DDGS
    except Exception as err:
        notify(f"  ddgs package missing: {err}  ->  run: pip install -r requirements.txt")
        return
    working = []
    for backend in config.WEB_BACKENDS:
        t = time.time()
        try:
            r = DDGS(timeout=config.WEB_TIMEOUT).text("python programming language", max_results=3, backend=backend)
            ok = bool(r)
            notify(f"  {backend:<11} {'OK, ' + str(len(r)) + ' results' if ok else 'no results'} ({time.time() - t:.1f}s)")
            if ok:
                working.append(backend)
        except Exception as err:
            notify(f"  {backend:<11} FAILED: {str(err).splitlines()[0][:90] if str(err) else type(err).__name__}")
    try:
        import bs4  # noqa: F401
        notify("  page reading  OK")
    except Exception:
        notify("  page reading  unavailable (pip install beautifulsoup4); snippets will be used instead")
    notify("(web search is working)" if working else
           "(no search engine worked: check your internet connection or try again in a minute)")
