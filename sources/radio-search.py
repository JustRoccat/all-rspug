#!/usr/bin/env python3
import json, sys
from pathlib import Path

DIR = Path(__file__).resolve().parent / "radio"
COUNTRIES = {
    "pl": "Poland", "poland": "Poland",
    "de": "Germany", "germany": "Germany", "niemcy": "Germany",
    "fr": "France", "france": "France", "francja": "France",
    "se": "Sweden", "sweden": "Sweden", "szwecja": "Sweden",
    "no": "Norway", "norway": "Norway", "norwegia": "Norway",
    "fi": "Finland", "finland": "Finland", "finlandia": "Finland",
    "nl": "Netherlands", "netherlands": "Netherlands", "holandia": "Netherlands",
    "uk": "United-Kingdom", "britain": "United-Kingdom",
    "us": "USA", "usa": "USA",
    "jp": "Japan", "japan": "Japan", "japonia": "Japan",
}

q = sys.argv[1] if len(sys.argv) > 1 else ""
try:
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 10
except ValueError:
    n = 10

files = list(DIR.glob("*.m3u"))
country_filter = None
if ":" in q:
    maybe_c, rest = q.split(":", 1)
    if maybe_c.strip().lower() in COUNTRIES:
        country_filter = COUNTRIES[maybe_c.strip().lower()]
        q = rest.strip()

stations = []
for f in sorted(files):
    if country_filter and f.stem != country_filter:
        continue
    tag = f.stem.replace("-", " ")
    title = None
    try:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("#EXTINF:"):
                title = line.split(",", 1)[1].strip() if "," in line else "Unknown"
            elif line and not line.startswith("#") and title:
                stations.append({"title": title, "url": line, "country": tag})
                title = None
    except OSError:
        continue

ql = q.lower()
out = []
for i, s in enumerate(stations):
    if ql and ql not in s["title"].lower():
        continue
    out.append({
        "id": f"radio-{i}",
        "title": f"{s['title']} [{s['country']}]" if not country_filter else s["title"],
        "webpage_url": s["url"],
        "uploader": s["country"],
        "duration": 0,
    })
    if len(out) >= n:
        break
print(json.dumps(out))
