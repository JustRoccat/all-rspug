#!/usr/bin/env python3
import json
import sys
import urllib.parse
import urllib.request

query, limit = sys.argv[1], max(1, int(sys.argv[2]))
url = (
    "https://discoveryprovider.audius.co/v1/tracks/search?query="
    + urllib.parse.quote_plus(query)
    + f"&limit={limit}"
)
try:
    req = urllib.request.Request(url, headers={"User-Agent": "rs-pug/1.0"})
    with urllib.request.urlopen(req, timeout=20) as response:
        data = json.load(response)
except Exception as err:
    sys.stderr.write(f"audius search failed: {err}\n")
    sys.exit(1)
songs = []
for track in data.get("data") or []:
    if not isinstance(track, dict):
        continue
    title = str(track.get("title") or "")
    page = "https://audius.co" + str(track.get("permalink") or "")
    user = track.get("user") or {}
    uploader = user.get("handle") or user.get("name") if isinstance(user, dict) else None
    duration = track.get("duration")
    try:
        duration = float(duration) if duration is not None else None
    except (TypeError, ValueError):
        duration = None
    if not title.strip() or not page.strip().removeprefix("https://audius.co"):
        continue
    songs.append({
        "id": str(track.get("id") or page),
        "title": title,
        "webpage_url": page,
        "uploader": uploader,
        "duration": duration,
    })
print(json.dumps(songs[:limit]))
