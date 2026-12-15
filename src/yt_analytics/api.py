"""Small read-only YouTube Data API client. Never prints keys or request URLs."""

import time
from collections import Counter

import requests


class APIError(RuntimeError):
    pass


class YouTubeClient:
    def __init__(self, key, session=None):
        if not key:
            raise APIError("Missing YOUTUBE_API_KEY. Copy .env.example to .env and add your key.")
        self.key = key
        self.session = session or requests.Session()
        self.calls = Counter()

    def get(self, endpoint, **params):
        for attempt in range(4):
            self.calls[endpoint] += 1
            try:
                response = self.session.get(
                    f"https://www.googleapis.com/youtube/v3/{endpoint}",
                    params={**params, "key": self.key},
                    timeout=(10, 40),
                )
            except requests.RequestException:
                if attempt < 3:
                    time.sleep(2**attempt)
                    continue
                raise APIError(
                    "YouTube connection failed after retries; check your network."
                ) from None
            if response.status_code == 429 or response.status_code >= 500:
                if attempt < 3:
                    time.sleep(2**attempt)
                    continue
            try:
                payload = response.json()
            except ValueError:
                raise APIError("YouTube returned an unreadable response.") from None
            if not response.ok:
                errors = payload.get("error", {}).get("errors", [])
                reason = errors[0].get("reason", "unknown") if errors else "unknown"
                # Only expose a known diagnostic, never a server message containing credentials.
                hints = {
                    "quotaExceeded": "Quota exceeded; check Google Cloud quotas and retry after reset.",
                    "dailyLimitExceeded": "Daily quota exceeded; check Google Cloud quotas.",
                    "keyInvalid": "API key invalid; check .env.",
                    "accessNotConfigured": "Enable YouTube Data API v3 in the key's project.",
                    "ipRefererBlocked": "Key application restrictions do not match this machine.",
                    "playlistNotFound": "Uploads playlist is unavailable.",
                }
                raise APIError(
                    hints.get(reason, f"YouTube request failed (HTTP {response.status_code}).")
                )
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
