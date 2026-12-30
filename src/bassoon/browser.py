"""Optional JavaScript rendering in a time-limited subprocess.

The operator must enforce network isolation and public-only egress at the proxy
and OS boundary. Browser routing is defense in depth.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import sys
from urllib.parse import urlsplit


class BrowserFetcher:
    def __init__(self, config):
        self.config = config

    async def render(self, url: str, body: bytes) -> bytes:
        proxy = os.environ.get("BASSOON_BROWSER_PROXY", "")
        if (os.environ.get("BASSOON_BROWSER_ISOLATED") != "1" or
                urlsplit(proxy).scheme not in {"http", "https"} or not urlsplit(proxy).hostname):
            raise ValueError("Browser rendering requires isolated egress and a configured proxy")
        payload = json.dumps({"url": url, "body": base64.b64encode(body).decode(),
                              "proxy": proxy, "timeout": self.config.timeout,
                              "max_bytes": self.config.max_bytes,
                              "user_agent": self.config.user_agent})
        def run() -> bytes:
            try:
                proc = subprocess.run([sys.executable, "-m", "bassoon.browser", "--worker"],
                                      input=payload.encode(), capture_output=True,
                                      timeout=self.config.timeout + 10, check=False)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Browser rendering timed out") from exc
            if proc.returncode:
                raise ValueError("Browser worker failed: " + proc.stderr.decode(errors="replace")[:500])
            if len(proc.stdout) > self.config.max_bytes:
                raise ValueError("Rendered page exceeds byte limit")
            return proc.stdout
        return await asyncio.to_thread(run)


def worker() -> None:
    from playwright.sync_api import sync_playwright
    data = json.load(sys.stdin)
    url = data["url"]
    initial = base64.b64decode(data["body"])
    origin = urlsplit(url)
    used_initial = False
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            proxy={"server": data["proxy"]},
            args=["--proxy-bypass-list=<-loopback>", "--disable-background-networking"])
        context = browser.new_context(service_workers="block", user_agent=data["user_agent"],
                                      accept_downloads=False)
        def route_request(route):
            nonlocal used_initial
            request = route.request
            target = urlsplit(request.url)
            if request.is_navigation_request():
                if not used_initial and request.url == url:
                    used_initial = True
                    route.fulfill(status=200, content_type="text/html; charset=utf-8", body=initial)
                else:
                    route.abort()
            elif (target.scheme in {"http", "https"} and target.scheme == origin.scheme
                  and target.netloc == origin.netloc):
                route.continue_()
            else:
                route.abort()
        context.route("**/*", route_request)
        if hasattr(context, "route_web_socket"):
            context.route_web_socket("**/*", lambda socket: socket.close())
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=data["timeout"] * 1000)
        # A bounded settling interval permits initial client-side rendering.
        page.wait_for_timeout(500)
        output = page.content().encode()
        context.close()
        browser.close()
    if len(output) > data["max_bytes"]:
        raise ValueError("Rendered page exceeds byte limit")
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    if sys.argv[1:] != ["--worker"]:
        raise SystemExit("Internal browser worker")
    worker()

