#!/usr/bin/env python3
import json, sys, urllib.request, xml.etree.ElementTree as ET

FEEDS = {
}

q = sys.argv[1] if len(sys.argv) > 1 else ""
try:
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
except ValueError:
    n = 20

feed = q if q.startswith("http") else FEEDS.get(q.lower(), "")
if not feed:
    print(json.dumps([]))
    sys.exit(0)

try:
    req = urllib.request.Request(feed, headers={"User-Agent": "rs-pug/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        root = ET.fromstring(r.read())
except Exception as e:
    print(json.dumps([]))
    print(f"podcast-search error: {e}", file=sys.stderr)
    sys.exit(0)

chan = root.find("channel")
show = chan.findtext("title") if chan is not None else feed
out = []
for item in root.findall(".//item"):
    enc = item.find("enclosure")
    url = enc.get("url") if enc is not None else ""
    if not url:
        continue
    title = item.findtext("title") or "Episode"
    pub = item.findtext("pubDate") or ""
    dur = item.findtext("{http://www.itunes.com/dtds/podcast-1.0.dtd}duration") or ""
    out.append({
        "id": url,
        "title": title,
        "webpage_url": url,
        "uploader": f"{show} {pub[:16]}".strip(),
        "duration": 0,
    })
    if len(out) >= n:
        break
print(json.dumps(out))
