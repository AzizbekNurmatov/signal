"""Small read-only YouTube Data API client. Never prints keys or request URLs."""

from __future__ import annotations

import time
from collections import Counter

import requests


class APIError(RuntimeError):
    pass


class QuotaExceededError(APIError):
    """Raised when local daily quota budget is exhausted or YouTube reports quotaExceeded."""


class YouTubeClient:
    def __init__(self, key, session=None, *, quota_tracker=None, allow_reserve: bool = True):
        if not key:
            raise APIError("Missing YOUTUBE_API_KEY. Copy .env.example to .env and add your key.")
        self.key = key
        self.session = session or requests.Session()
        self.calls = Counter()
        self.quota_tracker = quota_tracker
        self.allow_reserve = allow_reserve

    def _record_quota(
        self,
        endpoint: str,
        *,
        status_code: int | None = None,
        success: bool = True,
        error_reason: str | None = None,
    ) -> None:
        if self.quota_tracker is not None:
            self.quota_tracker.record_request(
                endpoint,
                status_code=status_code,
                success=success,
                error_reason=error_reason,
            )

    def get(self, endpoint, *, allow_reserve: bool | None = None, **params):
        use_reserve = self.allow_reserve if allow_reserve is None else allow_reserve
        for attempt in range(4):
            if self.quota_tracker is not None:
                ok, reason = self.quota_tracker.can_spend(endpoint, allow_reserve=use_reserve)
                if not ok:
                    raise QuotaExceededError(reason or "Daily API quota budget reached.")
            self.calls[endpoint] += 1
            try:
                response = self.session.get(
                    f"https://www.googleapis.com/youtube/v3/{endpoint}",
                    params={**params, "key": self.key},
                    timeout=(10, 40),
                )
            except requests.RequestException:
                self._record_quota(endpoint, success=False, error_reason="network_error")
                if attempt < 3:
                    time.sleep(2**attempt)
                    continue
                raise APIError(
                    "YouTube connection failed after retries; check your network."
                ) from None
            if response.status_code == 429 or response.status_code >= 500:
                self._record_quota(
                    endpoint,
                    status_code=response.status_code,
                    success=False,
                    error_reason=f"http_{response.status_code}",
                )
                if attempt < 3:
                    time.sleep(2**attempt)
                    continue
            try:
                payload = response.json()
            except ValueError:
                self._record_quota(
                    endpoint,
                    status_code=response.status_code,
                    success=False,
                    error_reason="invalid_json",
                )
                raise APIError("YouTube returned an unreadable response.") from None
            if not response.ok:
                errors = payload.get("error", {}).get("errors", [])
                reason = errors[0].get("reason", "unknown") if errors else "unknown"
                self._record_quota(
                    endpoint,
                    status_code=response.status_code,
                    success=False,
                    error_reason=reason,
                )
                # Only expose a known diagnostic, never a server message containing credentials.
                hints = {
                    "quotaExceeded": "Quota exceeded; check Google Cloud quotas and retry after reset.",
                    "dailyLimitExceeded": "Daily quota exceeded; check Google Cloud quotas.",
                    "keyInvalid": "API key invalid; check .env.",
                    "accessNotConfigured": "Enable YouTube Data API v3 in the key's project.",
                    "ipRefererBlocked": "Key application restrictions do not match this machine.",
                    "playlistNotFound": "Uploads playlist is unavailable.",
                }
                message = hints.get(reason, f"YouTube request failed (HTTP {response.status_code}).")
                if reason in ("quotaExceeded", "dailyLimitExceeded"):
                    raise QuotaExceededError(message)
                raise APIError(message)
            self._record_quota(endpoint, status_code=response.status_code, success=True)
            return payload
        raise APIError("YouTube is temporarily unavailable after retries.")

    def pages(self, endpoint, pages=1, **params):
        token = None
        for _ in range(pages):
            payload = self.get(endpoint, **params, **({"pageToken": token} if token else {}))
            yield from payload.get("items", [])
            token = payload.get("nextPageToken")
            if not token:
                break

    def resources(self, endpoint, ids, part):
        ids = list(dict.fromkeys(ids))
        result = []
        for start in range(0, len(ids), 50):
            result.extend(
                self.get(endpoint, part=part, id=",".join(ids[start : start + 50])).get("items", [])
            )
        return result

    def videos(self, ids):
        return self.resources("videos", ids, "snippet,statistics,contentDetails")

    def channels(self, ids):
        return self.resources("channels", ids, "snippet,statistics,contentDetails")

    def recent_uploads(self, playlist_id, count):
        items = self.pages(
            "playlistItems",
            pages=1,
            part="contentDetails",
            playlistId=playlist_id,
            maxResults=count,
        )
        return [x["contentDetails"]["videoId"] for x in items]
