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


def channel_report(channel_url, limit=10):
    handle = re.search(r"@([\w.\-]+)", channel_url)
    if not handle:
        raise ValueError(f"unsupported channel URL: {channel_url}")
    ch = _get("channels", part="statistics,contentDetails", forHandle="@" + handle.group(1))
    if not ch.get("items"):
        raise ValueError(f"channel not found: @{handle.group(1)}")
    channel = ch["items"][0]
    subs = None if channel["statistics"].get("hiddenSubscriberCount") else _int(channel["statistics"].get("subscriberCount"))
    uploads = channel["contentDetails"]["relatedPlaylists"]["uploads"]

    pl = _get("playlistItems", part="contentDetails", playlistId=uploads, maxResults=limit)
    ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
    if not ids:
        return {"subs": subs, "items": []}

    vids = _get("videos", part="snippet,statistics", id=",".join(ids))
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
    order = {vid: n for n, vid in enumerate(ids)}
    items.sort(key=lambda i: order.get(i["url"].split("v=")[-1], 99))
    return {"subs": subs, "items": items}
