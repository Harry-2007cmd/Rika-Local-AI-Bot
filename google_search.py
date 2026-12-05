"""Searches google.com in a real browser on this PC (no API key, no account).

Google only shows results to browsers that run JavaScript, so Rika drives the
Edge or Chrome that is already installed, through Playwright. If Google asks to
check that you are human, Rika opens a visible window and waits for YOU to do it;
she never tries to get around the check herself. The browser has its own profile
in data/google_profile, separate from your normal browser."""
import atexit
import os
import time
from urllib.parse import parse_qs, urlencode, urlparse

import config

PROFILE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "google_profile")


class GoogleBlocked(Exception):
    """Google showed a verification or consent page instead of results."""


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


class GoogleBrowser:
    """One browser kept open between searches, so only the first search is slow."""

    def __init__(self):
        self._pw = self._context = None
        self.visible = config.GOOGLE_SHOW_BROWSER

    def _launch(self):
        from playwright.sync_api import sync_playwright

        if self._pw is None:
            self._pw = sync_playwright().start()
        errors = []
        for channel in config.GOOGLE_BROWSERS:
            try:
                self._context = self._pw.chromium.launch_persistent_context(
                    PROFILE_DIR, headless=not self.visible, locale="en-IN",
                    channel=None if channel == "chromium" else channel)
                return
            except Exception as err:
                errors.append(f"{channel}: {str(err).splitlines()[0][:60]}")
        self.close()
        raise RuntimeError("no browser could be started (" + "; ".join(errors) + ")")

    def _page(self):
        if self._context is not None:
            try:
                return self._context.pages[0] if self._context.pages else self._context.new_page()
            except Exception:                  # the window was closed by hand
                self._close_context()
        self._launch()
        return self._context.pages[0] if self._context.pages else self._context.new_page()

    def _load(self, url):
        page = self._page()
        page.goto(url, wait_until="domcontentloaded", timeout=config.GOOGLE_TIMEOUT * 1000)
        deadline = time.time() + config.GOOGLE_TIMEOUT
        while time.time() < deadline:
            if _is_blocked(page):
                raise GoogleBlocked()
            if page.query_selector("a h3"):
                break
            page.wait_for_timeout(200)
        return page

    def _wait_for_person(self, page):
        # always shown, even with status notes hidden: the user has to act
        print("\n(Google wants to check you are human: please complete it in the browser window)", flush=True)
        deadline = time.time() + config.GOOGLE_VERIFY_WAIT
        while time.time() < deadline:
            page.wait_for_timeout(1000)
            if not _is_blocked(page) and page.query_selector("a h3"):
                return
        raise GoogleBlocked()

    def search(self, query, freshness="any"):
        params = {"q": query, "hl": "en", "gl": config.GOOGLE_COUNTRY, "num": config.WEB_FETCH}
        if freshness in ("day", "week", "month", "year"):
            params["tbs"] = "qdr:" + freshness[0]
        url = "https://www.google.com/search?" + urlencode(params)
        try:
            page = self._load(url)
        except GoogleBlocked:
            if not config.GOOGLE_VERIFY_WAIT:
                raise
            if not self.visible:               # reopen where the person can see it
                self._close_context()
                self.visible = True
            page = self._page()
            page.goto(url, wait_until="domcontentloaded", timeout=config.GOOGLE_TIMEOUT * 1000)
            page.wait_for_timeout(1500)
            if _is_blocked(page):
                self._wait_for_person(page)
            else:
                page = self._load(url)
        results, seen = [], set()
        for r in page.evaluate(_EXTRACT_JS):
            link = _real_url(r["href"])
            if link and link not in seen and r["title"]:
                seen.add(link)
                results.append({"title": r["title"], "href": link, "body": r["body"]})
        return results[:config.WEB_FETCH]

    def _close_context(self):
        if self._context is not None:
            try:
                self._context.close()
            except Exception:
                pass
            self._context = None

    def close(self):
        self._close_context()
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None


browser = GoogleBrowser()
atexit.register(browser.close)
