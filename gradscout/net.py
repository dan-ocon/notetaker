"""Polite HTTP: per-host delay, robots.txt for pages and feeds, clear failures."""
import threading
import time
from urllib import robotparser
from urllib.parse import urlsplit

import requests

AGENT = "gradscout/0.1 (personal graduate-opening search)"
CHALLENGES = ("just a moment...", "verify you are human", "cf-challenge", "captcha-delivery",
              "enable javascript and cookies to continue")


class SourceError(Exception):
    """A source could not be searched. `status` is what the coverage table shows."""

    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


class Client:
    def __init__(self, delay=1.5, timeout=25):
        self.delay, self.timeout = delay, timeout
        self._robots, self._last, self._locks = {}, {}, {}
        self._guard = threading.Lock()

    def _lock(self, host):
        with self._guard:
            return self._locks.setdefault(host, threading.RLock())

    def _send(self, method, url, **kw):
        host = urlsplit(url).netloc
        headers = {"User-Agent": AGENT, **kw.pop("headers", {})}
        with self._lock(host):
            wait = self._last.get(host, 0) + self.delay - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                return requests.request(method, url, headers=headers, timeout=self.timeout, **kw)
            except requests.exceptions.ProxyError as e:
                raise SourceError("blocked", f"network policy or proxy refused {host}") from e
            except requests.RequestException as e:
                raise SourceError("error", f"{type(e).__name__} contacting {host}") from e
            finally:
                self._last[host] = time.monotonic()

    def _allowed(self, url):
        parts = urlsplit(url)
        root = f"{parts.scheme}://{parts.netloc}"
        with self._lock(parts.netloc):
            if root not in self._robots:
                r = self._send("GET", root + "/robots.txt")
                rules = robotparser.RobotFileParser()
                if r.status_code in (401, 403):
                    raise SourceError("blocked", "site refuses automated access")
                elif r.status_code >= 500:
                    raise SourceError("error", f"robots.txt returned HTTP {r.status_code}")
                elif r.status_code >= 400:
                    rules.allow_all = True
                else:
                    rules.parse(r.text.splitlines())
                self._robots[root] = rules
            return self._robots[root].can_fetch(AGENT, url)

    def page(self, url):
        """Fetch a web page or feed, only if robots.txt permits it."""
        if not self._allowed(url):
            raise SourceError("disallowed", "robots.txt does not permit automated access")
        r = self._check(self._send("GET", url))
        if any(c in r.text[:6000].lower() for c in CHALLENGES):
            raise SourceError("blocked", "site served a bot challenge")
        return r

    def api(self, method, url, **kw):
        """Call a documented public API (robots.txt governs crawling, not these)."""
        r = self._send(method, url, **kw)
        if r.status_code == 429:
            time.sleep(min(int(r.headers.get("Retry-After", "5")) if
                           r.headers.get("Retry-After", "5").isdigit() else 5, 30))
            r = self._send(method, url, **kw)
        try:
            return self._check(r).json()
        except ValueError as e:
            raise SourceError("error", "API did not return JSON") from e

    @staticmethod
    def _check(r):
        if r.status_code == 429 or "throttle_violation" in r.text[:500]:
            raise SourceError("rate limited", "too many requests from this network; try later or add a key")
        if r.status_code in (401, 403):
            raise SourceError("blocked", f"site refused automated access (HTTP {r.status_code})")
        if r.status_code >= 400:
            raise SourceError("error", f"HTTP {r.status_code}")
        return r
