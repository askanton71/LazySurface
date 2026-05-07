from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any

from cloud_entrypoints.providers.base import CollectorError


class ApiClient:
    def __init__(self, base_url: str, headers: Mapping[str, str], timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = dict(headers)
        self.timeout = timeout

    def get(self, path_or_url: str, params: Mapping[str, object] | None = None) -> dict[str, Any]:
        url = self._url(path_or_url, params=params)
        request = urllib.request.Request(url, headers=self.headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise CollectorError(f"HTTP {exc.code} from {url}: {body}") from exc
        except urllib.error.URLError as exc:
            raise CollectorError(f"request failed for {url}: {exc.reason}") from exc

        if not payload:
            return {}
        try:
            loaded = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise CollectorError(f"invalid JSON from {url}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise CollectorError(f"unexpected JSON shape from {url}")
        return loaded

    def _url(self, path_or_url: str, params: Mapping[str, object] | None = None) -> str:
        if path_or_url.startswith(("http://", "https://")):
            url = path_or_url
        else:
            url = f"{self.base_url}/{path_or_url.lstrip('/')}"

        if not params:
            return url

        filtered = {key: value for key, value in params.items() if value is not None}
        if not filtered:
            return url

        separator = "&" if "?" in url else "?"
        query = urllib.parse.urlencode(filtered)
        return f"{url}{separator}{query}"

