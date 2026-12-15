from .api import APIError
from .db import save


def discover(
    client,
    conn,
    *,
    query=None,
    category=None,
    region="US",
    pages=1,
    order="relevance",
    days=30,
    baseline_size=10,
):
    from datetime import datetime, timedelta, timezone

    if query or category:
        params = dict(
            part="snippet",
            type="video",
            maxResults=50,
            regionCode=region,
            order=order,
            publishedAfter=(datetime.now(timezone.utc) - timedelta(days=days))
            .isoformat()
            .replace("+00:00", "Z"),
        )
        if query:
            params["q"] = query
        if category:
            params["videoCategoryId"] = category
        hits = list(client.pages("search", pages=pages, **params))
        ids = [x["id"]["videoId"] for x in hits]
    else:
        hits = list(
            client.pages(
                "videos",
                pages=pages,
                part="snippet,statistics,contentDetails",
                chart="mostPopular",
                regionCode=region,
                maxResults=50,
            )
        )
        ids = [x["id"] for x in hits]
    videos = client.videos(ids) if query or category else hits
    channels = client.channels([x["snippet"]["channelId"] for x in videos])
    baseline = {}
    warnings = []
    for channel in channels:
        playlist = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
        if not baseline_size or not playlist:
            continue
        try:
            baseline[channel["id"]] = client.recent_uploads(playlist, baseline_size)
        except APIError as exc:
            warnings.append(f"Baseline unavailable for {channel['id']}: {exc}")
    extra_ids = {vid for ids_ in baseline.values() for vid in ids_} - set(ids)
    videos.extend(client.videos(sorted(extra_ids)))
    source = f"search:{query or '*'}:category={category or '*'}:region={region}"
    if not (query or category):
        source = f"mostPopular:region={region}"
    save(conn, videos, channels, discovery_ids=ids, source=source, baseline=baseline)
    return len(set(ids)), len({x["id"] for x in videos}), warnings


def refresh(client, conn):
    ids = [r[0] for r in conn.execute("SELECT id FROM videos")]
    videos = client.videos(ids)
    channels = client.channels([r[0] for r in conn.execute("SELECT id FROM channels")])
    save(conn, videos, channels)
    # Missing/private/deleted videos cannot remain in reports after a successful full fetch.
    available = {v["id"] for v in videos}
    channel_ids = {c["id"] for c in channels}
    with conn:
        conn.executemany("DELETE FROM videos WHERE id=?", [(x,) for x in set(ids) - available])
        old = {r[0] for r in conn.execute("SELECT id FROM channels")}
        conn.executemany("DELETE FROM channels WHERE id=?", [(x,) for x in old - channel_ids])
    return len(videos)
