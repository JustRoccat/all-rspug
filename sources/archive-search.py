#!/usr/bin/env python3
import json
import re
import sys
import urllib.parse
import urllib.request

API = "https://archive.org/advancedsearch.php"
SPECIAL = re.compile(r'[+\-&|!(){}\[\]^"~*?:\\/]')

def first(value):
    """The API returns either a string or a list of strings."""
    if isinstance(value, list):
        value = value[0] if value else ""
    return str(value or "").strip()

def build_url(query, limit):
    clean = " ".join(SPECIAL.sub(" ", query).split())
    if not clean:
        raise ValueError("empty query")
    params = [
        ("q", f"({clean}) AND mediatype:audio"),
        ("fl[]", "identifier"),
        ("fl[]", "title"),
        ("fl[]", "creator"),
        ("sort[]", "downloads desc"),
        ("rows", str(limit)),
        ("page", "1"),
        ("output", "json"),
    ]
    return API + "?" + urllib.parse.urlencode(params)

def parse(data, limit):
    songs = []
    for doc in (data.get("response") or {}).get("docs") or []:
        ident = first(doc.get("identifier"))
        title = first(doc.get("title"))
        if not ident or not title:
            continue
        songs.append({
            "id": ident,
            "title": title,
            "webpage_url": "https://archive.org/details/" + ident,
            "uploader": first(doc.get("creator")) or None,
        })
    return songs[:limit]

def main():
    if len(sys.argv) < 3:
        sys.exit("usage: archive-search.py QUERY LIMIT")
    query, limit = sys.argv[1], max(1, int(sys.argv[2]))
    req = urllib.request.Request(
        build_url(query, limit), headers={"User-Agent": "rs-pug/1.0"}
    )
    with urllib.request.urlopen(req, timeout=12) as response:
        data = json.load(response)
    print(json.dumps(parse(data, limit)))

if __name__ == "__main__":
    try:
        main()
    except Exception as err:
        print(f"archive-search: {err}", file=sys.stderr)
        sys.exit(1)
