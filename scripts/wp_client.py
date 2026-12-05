#!/usr/bin/env python3
"""Minimal WordPress REST client for the Oman subdirectory install."""

from __future__ import annotations

import base64
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

CTX = ssl.create_default_context()
DEFAULT_BASE = "https://rukn-eltatawer.com/om"


class WP:
    def __init__(self, base: str, user: str, app_password: str):
        self.base = base.rstrip("/")
        token = base64.b64encode(f"{user}:{app_password}".encode()).decode()
        self.headers = {
            "Authorization": f"Basic {token}",
            "User-Agent": "RuknOmanTaxonomy/1.1",
            "Accept": "application/json",
        }

    def url(self, route: str, **query) -> str:
        q = {"rest_route": route}
        q.update({k: v for k, v in query.items() if v is not None})
        return self.base + "/index.php?" + urllib.parse.urlencode(q)

    def request(self, method: str, route: str, data=None, query=None, attempts: int = 4):
        headers = dict(self.headers)
        body = None
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        last = (599, {"message": "no attempt"}, {})
        for i in range(attempts):
            req = urllib.request.Request(
                self.url(route, **(query or {})),
                data=body,
                headers=headers,
                method=method,
            )
            try:
                with urllib.request.urlopen(req, context=CTX, timeout=180) as resp:
                    raw = resp.read()
                    parsed = json.loads(raw) if raw else {}
                    return resp.status, parsed, dict(resp.headers)
            except (TimeoutError, OSError) as e:
                last = (599, {"message": str(e)[:200]}, {})
            except urllib.error.HTTPError as e:
                raw = e.read().decode("utf-8", "replace")
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    parsed = {"message": raw[:800], "status": e.code}
                if e.code in (429, 500, 502, 503, 504):
                    last = (e.code, parsed, dict(e.headers))
                else:
                    return e.code, parsed, dict(e.headers)
            time.sleep(0.6 * (i + 1))
        return last

    def get(self, route: str, **query):
        return self.request("GET", route, query=query)

    def post(self, route: str, data=None, **query):
        return self.request("POST", route, data=data, query=query)

    def list_all(self, route: str, **query) -> list:
        items = []
        page = 1
        query = dict(query)
        query.setdefault("per_page", 100)
        while True:
            query["page"] = page
            code, data, hdrs = self.get(route, **query)
            if code != 200:
                raise RuntimeError(f"list {route} failed {code}: {data}")
            if not isinstance(data, list) or not data:
                break
            items.extend(data)
            pages = int(hdrs.get("X-WP-TotalPages") or hdrs.get("x-wp-totalpages") or 1)
            if page >= pages:
                break
            page += 1
        return items
