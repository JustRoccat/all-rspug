# Custom sources for rs-pug

Drop-in `command` sources for `~/.config/rs-pug/config.toml`. Each script takes
`QUERY LIMIT` and prints a JSON array of `{id, title, webpage_url, uploader, duration}`.

## What's here

| script | what it does |
|---|---|
| `radio-search.py` | 1300+ FM stations from local M3U lists (`radio/`: PL DE FR SE NO FI NL UK US JP). `de:metal` searches one country, plain text searches all. No network at search time. |
| `podcast-search.py` | Any RSS feed: query is a feed URL or a nickname from `FEEDS` in the script. |
| `audius-search.py` | Audius track search via public API. |
| `archive-search.py` | Internet Archive audio search. |

## Setup

```toml
[[search.custom_sources]]
name = "Radio"
type = "command"
command = [
    "/home/you/.config/rs-pug/scripts/radio-search.py",
    "{query}",
    "{limit}",
]
timeout_secs = 15
```

Copy the script to `~/.config/rs-pug/scripts/` (for radio also the `radio/` dir
with M3U lists), then check with `rs-pug --validate`.
