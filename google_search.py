"""Searches google.com in a real browser on this PC, always in the background.

Google only shows results to browsers that run JavaScript, so Rika drives a real
browser through Playwright: Firefox first, then Chrome (never Edge). The window is
hidden and every browser keeps its own profile in data/google_profile_<browser>,
separate from your normal browser, so cookies and consent choices are remembered.

Rika never opens a window and never tries to solve or get around Google's
"are you a robot" check. If a browser is shown that page, it is left alone for a
few minutes and the next browser is tried; if all of them are blocked, the normal
search engines in websearch.py answer instead. Nothing is shown to you."""
import atexit
import os
import re
import time
from urllib.parse import parse_qs, urlencode, urlparse

import config

PROFILE_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
ALLOWED_BROWSERS = ("firefox", "chrome", "chromium")      # Edge is deliberately not on the list


class GoogleBlocked(Exception):
    """Google showed a verification page instead of results."""


# Reads results by structure (a link that wraps a heading), not by Google's class
# names, which change often. Ads sit outside #rso and are not collected.
_EXTRACT_JS = r"""
() => {
  const root = document.querySelector('#rso') || document.querySelector('#search') || document.body;
  const out = [];
  for (const h3 of root.querySelectorAll('a h3')) {
    const a = h3.closest('a');
    let box = a;
    while (box.parentElement && box.parentElement !== root &&
           box.parentElement.querySelectorAll('a h3').length === 1) box = box.parentElement;
    const title = h3.innerText.trim();
    const body = box.innerText.split('\n').map(s => s.trim())
      .filter(s => s.length > 40 && s !== title && !s.startsWith('http')).join(' ');
    out.push({title: title, href: a.href, body: body.slice(0, 500)});
  }
  return out;
}
"""


def _real_url(href):
    p = urlparse(href)
    host = p.netloc.lower()
    if "google." in host and p.path == "/url":                # redirect link
        q = parse_qs(p.query)
        return (q.get("q") or q.get("url") or [""])[0]
    if host.startswith(("www.google.", "google.")):           # Google's own pages
        return ""
    return href if p.scheme in ("http", "https") else ""


def _is_blocked(page):
    url = page.url
    if "/sorry/" in url or "consent.google." in url:
        return True
    return page.query_selector("#captcha-form, iframe[src*='recaptcha']") is not None


def _accept_consent(page):
    """Click through Google's cookie notice, as a person would (only seen in some countries)."""
    if "consent.google." not in page.url:
        return
    try:
        page.get_by_role("button", name=re.compile(r"reject all|accept all", re.I)).first.click(timeout=3000)
        page.wait_for_load_state("domcontentloaded", timeout=config.GOOGLE_TIMEOUT * 1000)
    except Exception:
        pass


class GoogleBrowser:
    """Browsers kept open (hidden) between searches, so only the first search is slow."""

    def __init__(self):
        self._pw = None
        self._contexts = {}        # browser name -> its open Playwright context
        self._rest = {}            # browser name -> time until which it is skipped
        self.visible = config.GOOGLE_SHOW_BROWSER      # for testing only; never shown by default

    def _names(self):
        return [n for n in config.GOOGLE_BROWSERS if n in ALLOWED_BROWSERS]

    def _launch(self, name):
        from playwright.sync_api import sync_playwright

        if self._pw is None:
            self._pw = sync_playwright().start()
        profile = os.path.join(PROFILE_ROOT, f"google_profile_{name}")
        if name == "firefox":
            return self._pw.firefox.launch_persistent_context(
                profile, headless=not self.visible, locale="en-IN")
        return self._pw.chromium.launch_persistent_context(
            profile, headless=not self.visible, locale="en-IN",
            channel=None if name == "chromium" else name)

    def _page(self, name):
        context = self._contexts.get(name)
        if context is not None:
            try:
                return context.pages[0] if context.pages else context.new_page()
            except Exception:                  # the browser was closed from outside
                self._close_context(name)
        self._contexts[name] = self._launch(name)
        context = self._contexts[name]
        return context.pages[0] if context.pages else context.new_page()

    def _load(self, name, url):
        page = self._page(name)
        page.goto(url, wait_until="domcontentloaded", timeout=config.GOOGLE_TIMEOUT * 1000)
        _accept_consent(page)
        deadline = time.time() + config.GOOGLE_TIMEOUT
        while time.time() < deadline:
            if _is_blocked(page):
                raise GoogleBlocked()
            if page.query_selector("a h3"):
                break
            page.wait_for_timeout(200)
        return page

    def _search_in(self, name, url):
        page = self._load(name, url)
        results, seen = [], set()
        for r in page.evaluate(_EXTRACT_JS):
            link = _real_url(r["href"])
            if link and link not in seen and r["title"]:
                seen.add(link)
                results.append({"title": r["title"], "href": link, "body": r["body"]})
        return results

    def search(self, query, freshness="any"):
        params = {"q": query, "hl": "en", "gl": config.GOOGLE_COUNTRY, "num": config.WEB_FETCH}
        if freshness in ("day", "week", "month", "year"):
            params["tbs"] = "qdr:" + freshness[0]
        url = "https://www.google.com/search?" + urlencode(params)
        notes, blocked = [], False
        for name in self._names():                 # Firefox first, then Chrome
            if time.time() < self._rest.get(name, 0):
                notes.append(f"{name}: skipped, it was blocked a moment ago")
                continue
            try:
                results = self._search_in(name, url)
                if results:
                    return results[:config.WEB_FETCH]
                notes.append(f"{name}: no results")
            except GoogleBlocked:
                blocked = True
                notes.append(f"{name}: Google showed a verification page")
                self._rest[name] = time.time() + config.WEB_ENGINE_REST
                self._close_context(name)
            except Exception as err:
                text = str(err).splitlines()[0][:70] if str(err) else type(err).__name__
                if "Executable doesn't exist" in str(err) or "playwright install" in str(err):
                    text = f"not installed for Playwright (run: playwright install {name})"
                notes.append(f"{name}: {text}")
                self._rest[name] = time.time() + config.WEB_ENGINE_REST
                self._close_context(name)
        message = "; ".join(notes) or "no browser is set in GOOGLE_BROWSERS"
        raise GoogleBlocked(message) if blocked else RuntimeError(message)

    def _close_context(self, name):
        context = self._contexts.pop(name, None)
        if context is not None:
            try:
                context.close()
            except Exception:
                pass

    def close(self):
        for name in list(self._contexts):
            self._close_context(name)
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None


browser = GoogleBrowser()
atexit.register(browser.close)
