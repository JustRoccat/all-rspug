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
| `soulseek-search.py` | Soulseek search via local daemon (needs `aioslsk`, see Setup below) (no comments because i feel like an asshole and i want it harder to read, love you too guys) |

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

## Soulseek

Needs `aioslsk` (`pip install aioslsk`) and a config at
`~/.config/rs-pug/soulseek.toml`:

```toml
username = "your-nick"
password = "your-pass"
http_port = 47821
download_dir = "/dev/shm/rs-pug-slsk"
stream_mode = "fifo"
idle_exit_secs = 1800
listen_port = 60000
```

`[[search.custom_sources]]` entry:

```toml
[[search.custom_sources]]
name = "Soulseek"
type = "command"
command = [
    "/home/you/.config/rs-pug/scripts/soulseek-search.py",
    "{query}",
    "{limit}",
]
timeout_secs = 45
```

First search spawns a daemon that holds one connection to
`server.slsknet.org:2416` and serves picked tracks over localhost HTTP
downloading them on demand. `fifo` streams peer to mpv with no files on disk.
The daemon exits after `idle_exit_secs` without use.
