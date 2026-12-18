"""Small read-only YouTube Data API client. Never prints keys or request URLs."""

from __future__ import annotations

import time
from collections import Counter

import requests


class APIError(RuntimeError):
    """Base error for YouTube Data API v3 failures."""

    category: str = "api_error"


class QuotaExceededError(APIError):
    """Raised when local daily quota budget is exhausted or YouTube reports quotaExceeded."""

    category: str = "quota_exhausted"


class AuthenticationError(APIError):
    """Raised when API credentials are missing, placeholder, invalid, or unauthorized."""

    category: str = "authentication_failed"


class RateLimitError(APIError):
    """Raised when YouTube rate-limits requests (HTTP 429 / rateLimitExceeded) after retries."""

    category: str = "rate_limited"


class TransientNetworkError(APIError):
    """Raised on transient network/timeout or HTTP 5xx failures after retries."""

    category: str = "transient_network"


_PLACEHOLDER_MARKERS = (
    "your_key",
    "your-key",
    "your_api_key",
    "replace_me",
    "changeme",
    "example",
    "paste_key",
)


def validate_api_key_format(key: str | None) -> tuple[bool, str | None]:
    """Validate that YOUTUBE_API_KEY is present and not an obvious placeholder.

    Never echoes or logs the key value.
    """
    if not key or not isinstance(key, str) or not key.strip():
        return False, "Missing YOUTUBE_API_KEY. Copy .env.example to .env and add your key."
    cleaned = key.strip()
    lower = cleaned.lower()
    if any(marker in lower for marker in _PLACEHOLDER_MARKERS):
        return False, "YOUTUBE_API_KEY appears to be a placeholder value; set a real key in .env."
    if any(ch.isspace() for ch in cleaned):
        return False, "YOUTUBE_API_KEY contains whitespace; check .env formatting."
    return True, None


_AUTH_REASONS = frozenset(
    {"keyInvalid", "accessNotConfigured", "ipRefererBlocked", "forbidden", "keyExpired"}
)
_QUOTA_REASONS = frozenset({"quotaExceeded", "dailyLimitExceeded"})
_RATE_LIMIT_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded"})


class YouTubeClient:
    def __init__(
        self,
        key,
        session=None,
        *,
        quota_tracker=None,
        allow_reserve: bool = True,
        backoff_base: float = 1.0,
    ):
        ok, err = validate_api_key_format(key)
        if not ok:
            raise AuthenticationError(err)
        self.key = key.strip()
        self.session = session or requests.Session()
        self.calls = Counter()
        self.quota_tracker = quota_tracker
        self.allow_reserve = allow_reserve
        self.backoff_base = max(0.0, float(backoff_base))

    def _sleep_backoff(self, attempt: int) -> None:
        if self.backoff_base > 0:
            time.sleep(self.backoff_base * (2**attempt))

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
        last_rate_limit = False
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
                    self._sleep_backoff(attempt)
                    continue
                raise TransientNetworkError(
                    "YouTube connection failed after retries; check your network."
                ) from None

            if response.status_code == 429 or response.status_code >= 500:
                last_rate_limit = response.status_code == 429
                self._record_quota(
                    endpoint,
                    status_code=response.status_code,
                    success=False,
                    error_reason=f"http_{response.status_code}",
                )
                if attempt < 3:
                    self._sleep_backoff(attempt)
                    continue
                if last_rate_limit:
                    raise RateLimitError(
                        "YouTube rate limit (HTTP 429) persisted after retries."
                    )
                raise TransientNetworkError(
                    f"YouTube server error (HTTP {response.status_code}) persisted after retries."
                )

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
                if reason in _RATE_LIMIT_REASONS:
                    last_rate_limit = True
                    if attempt < 3:
                        self._sleep_backoff(attempt)
                        continue
                    raise RateLimitError(
                        "YouTube rate limit exceeded after retries; try again shortly."
                    )
                # Only expose a known diagnostic, never a server message containing credentials.
                hints = {
                    "quotaExceeded": "Quota exceeded; check Google Cloud quotas and retry after PT midnight reset.",
                    "dailyLimitExceeded": "Daily quota exceeded; check Google Cloud quotas.",
                    "keyInvalid": "API key invalid; check YOUTUBE_API_KEY in .env.",
                    "keyExpired": "API key expired; update YOUTUBE_API_KEY in .env.",
                    "accessNotConfigured": "Enable YouTube Data API v3 in the Google Cloud project.",
                    "ipRefererBlocked": "API key application/IP restrictions do not match this machine.",
                    "forbidden": "YouTube Data API access forbidden for this credential.",
                    "playlistNotFound": "Uploads playlist is unavailable.",
                }
                message = hints.get(reason, f"YouTube request failed (HTTP {response.status_code}).")
                if reason in _QUOTA_REASONS:
                    raise QuotaExceededError(message)
                if reason in _AUTH_REASONS or response.status_code == 401:
                    raise AuthenticationError(message)
                raise APIError(message)

            self._record_quota(endpoint, status_code=response.status_code, success=True)
            return payload

        if last_rate_limit:
            raise RateLimitError("YouTube rate limit persisted after retries.")
        raise TransientNetworkError("YouTube is temporarily unavailable after retries.")

    def validate_credentials(self, *, region: str = "US") -> tuple[bool, str | None]:
        """Verify API key works with a 1-unit videoCategories.list request."""
        try:
            self.get("videoCategories", part="snippet", regionCode=region)
            return True, None
        except APIError as exc:
            return False, str(exc)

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
