"""Official YouTube Data API v3 reader (no login, no browser).

Env: YOUTUBE_API_KEY (restricted to YouTube Data API v3 in Google Cloud).
Returns the same shape the report uses: subs, items with views/likes/comments.
Likes or comments can be hidden by the channel; those come back as None.
"""
import json
import os
import re
import urllib.parse
import urllib.request

API = "https://www.googleapis.com/youtube/v3"


def _get(endpoint, **params):
    params["key"] = os.environ["YOUTUBE_API_KEY"]
    url = f"{API}/{endpoint}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read())


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def channel_report(channel_url, limit=50):
    handle = re.search(r"@([\w.\-]+)", channel_url)
    if not handle:
        raise ValueError(f"unsupported channel URL: {channel_url}")
    ch = _get("channels", part="statistics,contentDetails", forHandle="@" + handle.group(1))
    if not ch.get("items"):
        raise ValueError(f"channel not found: @{handle.group(1)}")
    channel = ch["items"][0]
    subs = None if channel["statistics"].get("hiddenSubscriberCount") else _int(channel["statistics"].get("subscriberCount"))
    uploads = channel["contentDetails"]["relatedPlaylists"]["uploads"]

    ids, token = [], None
    while len(ids) < limit:  # playlist pages hold up to 50 uploads each
        params = {"part": "contentDetails", "playlistId": uploads, "maxResults": min(50, limit - len(ids))}
        if token:
            params["pageToken"] = token
        pl = _get("playlistItems", **params)
        ids += [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
        token = pl.get("nextPageToken")
        if not token:
            break
    if not ids:
        return {"subs": subs, "items": []}

    items = []
    for start in range(0, len(ids), 50):  # videos.list takes up to 50 ids per call
        vids = _get("videos", part="snippet,statistics", id=",".join(ids[start:start + 50]))
        items += _video_items(vids)
    order = {vid: n for n, vid in enumerate(ids)}
    items.sort(key=lambda i: order.get(i["url"].split("v=")[-1], 999))
    return {"subs": subs, "items": items}


def _video_items(vids):
    items = []
    for v in vids.get("items", []):
        st = v.get("statistics", {})
        items.append({
            "title": v["snippet"]["title"],
            "views": _int(st.get("viewCount")),
            "likes": _int(st.get("likeCount")),
            "comments": _int(st.get("commentCount")),
            "kind": "video",
            "url": f"https://www.youtube.com/watch?v={v['id']}",
        })
    return items
