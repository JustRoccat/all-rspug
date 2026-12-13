#!/usr/bin/env python3

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HOME = Path.home()
HERE = Path(__file__).resolve()
VENV_PY = HERE.parent / ".venv-slsk" / "bin" / "python3"
CONFIG_PATH = HOME / ".config" / "rs-pug" / "soulseek.toml"
RUN_DIR = HOME / ".cache" / "rs-pug" / "soulseek"
LOG_PATH = RUN_DIR / "daemon.log"
REGISTRY_PATH = RUN_DIR / "registry.json"

AUDIO_EXTS = {
    "mp3", "flac", "ogg", "oga", "opus", "m4a", "aac", "wav", "wma",
    "ape", "mpc", "mp4", "mka", "aiff", "aif", "wv", "ac3", "dsf", "dff",
}

DEFAULTS: dict = {
    "username": "",
    "password": "",
    "http_host": "127.0.0.1",
    "http_port": 47821,
    "download_dir": str(RUN_DIR / "downloads"),
    "stream_mode": "fifo",
    "idle_exit_secs": 1800,
    "search_min_wait": 3.0,
    "search_max_wait": 8.0,
    "search_stable_wait": 1.5,
    "listen_port": 60000,
    "server_hostname": "server.slsknet.org",
    "server_port": 2416,
}

START_WAIT_SECS = 30.0


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        import tomllib
        if CONFIG_PATH.exists():
            data = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            for key in list(cfg):
                if key in data and data[key] is not None:
                    cfg[key] = data[key]
    except Exception as exc:
        print(f"soulseek: config error: {exc}", file=sys.stderr)
    for env_key, cfg_key in (
        ("SLSK_USERNAME", "username"),
        ("SLSK_PASSWORD", "password"),
        ("SLSK_HTTP_PORT", "http_port"),
    ):
        if os.environ.get(env_key):
            cfg[cfg_key] = os.environ[env_key]
    cfg["download_dir"] = os.path.expanduser(str(cfg["download_dir"]))
    return cfg


def load_registry() -> dict:
    try:
        return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_registry(registry: dict) -> None:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(registry), encoding="utf-8")
    tmp.replace(REGISTRY_PATH)


def log(msg: str) -> None:
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def raise_fd_limit() -> None:
    try:
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        target = hard if hard != resource.RLIM_INFINITY else 65536
        target = min(target, 262144)
        if target > soft:
            resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
            log(f"raised open file limit to {target}")
    except Exception as exc:
        log(f"could not raise open file limit: {exc}")


def remote_path_parts(filename: str) -> list[str]:
    parts = [p for p in re.split(r"[\\/]+", filename) if p]
    return [p for p in parts if not p.startswith("@@")]


def title_from_path(filename: str) -> tuple[str, str | None]:
    parts = remote_path_parts(filename)
    if not parts:
        return filename, None
    stem = os.path.splitext(parts[-1])[0].strip()
    artist = None
    if len(parts) >= 3:
        artist = parts[-3].strip() or None
    elif len(parts) == 2:
        artist = parts[1].strip() or None
    if artist and artist.lower() in {"music", "audio", "mp3", "downloads", "files"}:
        artist = None
    if not stem:
        stem = parts[-1]
    return stem, artist


def result_id(username: str, filename: str) -> str:
    return hashlib.sha1(filename.encode("utf-8", "replace")).hexdigest()[:16]


def ext_of(filename: str) -> str:
    return os.path.splitext(filename)[1].lstrip(".").lower()


def base_url(cfg: dict) -> str:
    return f"http://{cfg['http_host']}:{int(cfg['http_port'])}"


def ping(cfg: dict, timeout: float = 1.5) -> dict | None:
    try:
        with urllib.request.urlopen(base_url(cfg) + "/ping", timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def log_tail(lines: int = 6) -> str:
    try:
        return "\n".join(LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except Exception:
        return "(no log)"


def ensure_daemon(cfg: dict) -> None:
    overall = time.monotonic() + START_WAIT_SECS
    last_error = "daemon did not become ready in time"
    for attempt in (1, 2):
        proc = None
        if ping(cfg, timeout=1.5) is None:
            RUN_DIR.mkdir(parents=True, exist_ok=True)
            python = str(VENV_PY) if VENV_PY.exists() else sys.executable
            with open(LOG_PATH, "ab") as logf:
                proc = subprocess.Popen(
                    [python, str(HERE), "--daemon"],
                    stdin=subprocess.DEVNULL,
                    stdout=logf,
                    stderr=logf,
                    start_new_session=True,
                    cwd=str(RUN_DIR),
                )
        while time.monotonic() < overall:
            state = ping(cfg, timeout=1.5)
            if state and state.get("ready"):
                return
            if proc is not None and proc.poll() is not None:
                last_error = f"daemon exited with code {proc.returncode}"
                break
            time.sleep(0.5)
        if attempt == 1 and (proc is None or proc.poll() is not None):
            time.sleep(2.0)
            continue
        break
    raise SystemExit(f"soulseek: {last_error} (see {LOG_PATH}):\n{log_tail()}")


def cmd_search(query: str, limit: int) -> None:
    cfg = load_config()
    if not query.strip():
        print("[]")
        return
    ensure_daemon(cfg)
    params = urllib.parse.urlencode({"q": query, "limit": str(limit)})
    try:
        with urllib.request.urlopen(
            base_url(cfg) + "/search?" + params, timeout=25.0
        ) as resp:
            payload = resp.read().decode("utf-8")
    except Exception as exc:
        raise SystemExit(f"soulseek: search failed: {exc} (see {LOG_PATH})") from exc
    try:
        songs = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"soulseek: bad daemon reply: {payload[:200]}") from exc
    print(json.dumps(songs))


def install_fifo_streaming() -> None:
    from aioslsk.transfer.manager import TransferManager

    if getattr(TransferManager, "_fifo_patched", False):
        return
    orig_download_file = TransferManager._download_file

    async def _download_file_fifo(self, transfer, connection):
        path = transfer.local_path
        if path is None:
            download_path, file_path = self._shares_manager.calculate_download_path(
                transfer.remote_path
            )
            path = os.path.join(download_path, file_path)
            transfer.local_path = path
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            if os.path.lexists(path) and not stat.S_ISFIFO(os.lstat(path).st_mode):
                os.remove(path)
            if not os.path.lexists(path):
                os.mkfifo(path, 0o600)
                log(f"fifo ready: {path}")
        except OSError as exc:
            log(f"fifo mkfifo {path}: {exc}")
        return await orig_download_file(self, transfer, connection)

    TransferManager._download_file = _download_file_fifo
    TransferManager._fifo_patched = True
    log("fifo streaming enabled (downloads are never written to disk)")


def wipe_download_dir(root: str) -> None:
    removed = 0
    for dirpath, _dirs, files in os.walk(root, topdown=False):
        for name in files:
            try:
                os.remove(os.path.join(dirpath, name))
                removed += 1
            except OSError:
                pass
        if dirpath != root:
            try:
                os.rmdir(dirpath)
            except OSError:
                pass
    if removed:
        log(f"cleared {removed} leftover(s) from {root}")


async def run_daemon() -> int:
    import asyncio

    from aioslsk.client import SoulSeekClient
    from aioslsk.settings import CredentialsSettings, Settings

    cfg = load_config()
    if not cfg["username"] or not cfg["password"]:
        print(
            f"soulseek: missing credentials, fill in {CONFIG_PATH}",
            file=sys.stderr,
        )
        return 2

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    Path(cfg["download_dir"]).mkdir(parents=True, exist_ok=True)
    if str(cfg.get("stream_mode", "fifo")) == "fifo":
        wipe_download_dir(str(cfg["download_dir"]))
    raise_fd_limit()
    try:
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 1_000_000:
            LOG_PATH.write_text("", encoding="utf-8")
    except Exception:
        pass

    settings = Settings(
        credentials=CredentialsSettings(
            username=str(cfg["username"]), password=str(cfg["password"])
        )
    )
    settings.network.server.hostname = str(cfg["server_hostname"])
    settings.network.server.port = int(cfg["server_port"])
    settings.network.listening.port = int(cfg["listen_port"])
    settings.network.listening.obfuscated_port = int(cfg["listen_port"]) + 1
    settings.network.upnp.enabled = False
    settings.network.server.reconnect.auto = True
    settings.rooms.auto_join = False
    settings.debug.search_for_parent = False
    settings.shares.scan_on_start = False
    settings.shares.download = str(cfg["download_dir"])

    import logging

    logging.basicConfig(
        level=logging.ERROR,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    logging.getLogger("aioslsk.transfer").setLevel(logging.INFO)

    client = SoulSeekClient(settings)
    if str(cfg.get("stream_mode", "fifo")) == "fifo":
        install_fifo_streaming()
    daemon = Daemon(cfg, client)

    import asyncio as _aio

    from aioslsk.network.network import Network as _Network
    from aioslsk.protocol.messages import CannotConnect

    p_sem = _aio.Semaphore(500)
    _orig_handle_ctp = _Network._handle_connect_to_peer

    async def _handle_connect_to_peer_capped(self, message, *args, **kwargs):
        if getattr(message, "typ", None) != "P":
            return await _orig_handle_ctp(self, message, *args, **kwargs)
        try:
            await _aio.wait_for(p_sem.acquire(), timeout=1.0)
        except TimeoutError:
            try:
                await self.server_connection.send_message(
                    CannotConnect.Request(
                        ticket=message.ticket, username=message.username
                    )
                )
            except Exception:
                pass
            return None
        try:
            return await _orig_handle_ctp(self, message, *args, **kwargs)
        finally:
            p_sem.release()

    _Network._handle_connect_to_peer = _handle_connect_to_peer_capped

    if os.environ.get("SLSK_DEBUG_FANOUT"):
        from aioslsk.network.connection import PeerConnection as _PeerConnection

        _counter = {"n": 0}
        _orig_conn = _PeerConnection.connect

        async def _traced_connect(self, *args, **kwargs):
            _counter["n"] += 1
            if _counter["n"] <= 3 or _counter["n"] % 250 == 0:
                import asyncio as _aio

                task = _aio.current_task()
                log(
                    f"PeerConnection.connect #{_counter['n']} "
                    f"{getattr(self, 'hostname', '?')}:{getattr(self, 'port', '?')} "
                    f"user={getattr(self, 'username', '?')} "
                    f"task={task.get_name() if task else '?'}"
                )
            return await _orig_conn(self, *args, **kwargs)

        _PeerConnection.connect = _traced_connect
        log("fanout tracing enabled")

    from aioslsk.events import TransferProgressEvent

    async def on_transfer_progress(event) -> None:
        for transfer, previous, current in event.updates:
            if previous.state != current.state:
                detail = ""
                if transfer.fail_reason:
                    detail = f" reason={transfer.fail_reason}"
                elif transfer.abort_reason:
                    detail = f" abort={transfer.abort_reason}"
                log(
                    f"transfer {transfer.username}: {previous.state.name} -> "
                    f"{current.state.name}{detail}"
                )

    daemon.transfer_listener = on_transfer_progress
    client.events.register(TransferProgressEvent, on_transfer_progress)

    await client.start()
    try:
        await client.login()
    except Exception as exc:
        print(f"soulseek: login failed: {exc}", file=sys.stderr)
        await client.stop()
        return 3
    daemon.ready = True
    log(f"logged in as {cfg['username']} (http on {cfg['http_host']}:{cfg['http_port']})")

    try:
        await daemon.serve()
    finally:
        try:
            await client.stop()
        except Exception:
            pass
    return 0


class Daemon:
    def __init__(self, cfg: dict, client) -> None:
        self.cfg = cfg
        self.client = client
        self.registry: dict = load_registry()
        self.ready = False
        self.last_activity = time.monotonic()
        self.active_streams = 0
        self.fifo_mode = str(cfg.get("stream_mode", "fifo")) == "fifo"
        self.search_lock = None
        self.server = None
        self._stream_owner: dict[str, dict] = {}

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    async def serve(self) -> None:
        import asyncio

        self.search_lock = asyncio.Lock()
        host, port = str(self.cfg["http_host"]), int(self.cfg["http_port"])
        self.server = await asyncio.start_server(
            self._handle_client, host, port, reuse_address=True
        )
        idle = float(self.cfg["idle_exit_secs"])
        while True:
            await asyncio.sleep(5.0)
            if (
                time.monotonic() - self.last_activity > idle
                and self.active_streams == 0
                and not self._transfers_active()
            ):
                log("idle, shutting down")
                self.server.close()
                if self.fifo_mode:
                    wipe_download_dir(self.cfg["download_dir"])
                return

    def _transfers_active(self) -> bool:
        from aioslsk.transfer.state import TransferState

        live = {
            TransferState.QUEUED,
            TransferState.INITIALIZING,
            TransferState.DOWNLOADING,
        }
        try:
            return any(t.state.VALUE in live for t in self.client.transfers.transfers)
        except Exception:
            return False

    async def _handle_client(self, reader, writer) -> None:
        import asyncio

        self.touch()
        try:
            raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=15)
        except Exception:
            writer.close()
            return
        head = raw.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        parts = head.split()
        if len(parts) < 2:
            writer.close()
            return
        method, target = parts[0].upper(), parts[1]
        headers = raw.decode("latin-1", "replace").split("\r\n")[1:]
        range_header = None
        user_agent = None
        for line in headers:
            if line.lower().startswith("range:"):
                range_header = line.split(":", 1)[1].strip()
            elif line.lower().startswith("user-agent:"):
                user_agent = line.split(":", 1)[1].strip()
        path, _, query = target.partition("?")
        params = urllib.parse.parse_qs(query)
        try:
            if path == "/ping":
                await self._send_json(
                    writer, {"ok": True, "ready": self.ready}
                )
            elif path == "/search":
                await self._handle_search(
                    writer,
                    (params.get("q") or [""])[0],
                    (params.get("limit") or ["20"])[0],
                )
            elif path.startswith("/play/"):
                log(
                    f"http {method} {path} range={range_header!r} "
                    f"ua={user_agent!r}"
                )
                await self._handle_play(
                    writer, path[len("/play/"):], range_header, method == "HEAD",
                    user_agent,
                )
            else:
                await self._send_json(writer, {"error": "not found"}, status="404 Not Found")
        except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
            pass
        except Exception as exc:
            log(f"http error on {path}: {exc!r}")
            try:
                await self._send_json(writer, {"error": str(exc)}, status="500 Internal Server Error")
            except Exception:
                pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    async def _send_json(self, writer, obj, status: str = "200 OK") -> None:
        body = json.dumps(obj).encode("utf-8")
        head = (
            f"HTTP/1.1 {status}\r\n"
            "Content-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Connection: close\r\n\r\n"
        )
        writer.write(head.encode("ascii") + body)
        await writer.drain()

    async def _handle_search(self, writer, query: str, limit_raw: str) -> None:
        if not self.ready:
            await self._send_json(
                writer, {"error": "not logged in yet"}, status="503 Service Unavailable"
            )
            return
        try:
            limit = max(1, min(int(limit_raw), 200))
        except ValueError:
            limit = 20
        if not query.strip():
            await self._send_json(writer, [])
            return
        songs = await self.search(query, limit)
        await self._send_json(writer, songs)

    async def search(self, query: str, limit: int) -> list[dict]:
        import asyncio

        async with self.search_lock:
            self.touch()
            request = await self.client.searches.search(query)
            min_wait = float(self.cfg["search_min_wait"])
            max_wait = float(self.cfg["search_max_wait"])
            stable_wait = float(self.cfg["search_stable_wait"])
            started = time.monotonic()
            last_count, last_change = -1, started
            while True:
                await asyncio.sleep(0.4)
                now = time.monotonic()
                count = sum(len(r.shared_items) for r in request.results)
                if count != last_count:
                    last_count, last_change = count, now
                elapsed = now - started
                if elapsed >= max_wait:
                    break
                if elapsed < min_wait:
                    continue
                if now - last_change >= stable_wait:
                    break
            songs = self.build_songs(request.results, limit)
            try:
                self.client.searches.remove_request(request)
            except Exception:
                pass
            await self.sweep_search_connections()
            self.touch()
            log(f"search {query!r}: {len(request.results)} peers, {len(songs)} songs")
            return songs

    async def sweep_search_connections(self) -> None:
        import asyncio

        from aioslsk.network.connection import (
            CloseReason,
            ConnectionState,
            PeerConnectionType,
        )

        doomed = [
            conn
            for conn in list(self.client.network.peer_connections)
            if getattr(conn, "connection_type", None) == PeerConnectionType.PEER
            and conn.state == ConnectionState.CONNECTED
        ]
        if not doomed:
            return
        await asyncio.gather(
            *[conn.disconnect(CloseReason.REQUESTED) for conn in doomed],
            return_exceptions=True,
        )
        log(f"swept {len(doomed)} idle search connections")

    def build_songs(self, results, limit: int) -> list[dict]:
        best: dict[str, dict] = {}
        for res in results:
            try:
                rank = (
                    1 if getattr(res, "has_free_slots", False) else 0,
                    int(getattr(res, "avg_speed", 0) or 0),
                    -int(getattr(res, "queue_size", 0) or 0),
                )
            except Exception:
                rank = (0, 0, 0)
            for item in getattr(res, "shared_items", []) or []:
                filename = item.filename
                if ext_of(filename) not in AUDIO_EXTS:
                    continue
                size = int(item.filesize or 0)
                if size <= 0:
                    continue
                entry = best.get(filename)
                if entry is None:
                    entry = best[filename] = {
                        "cands": [],
                        "file": filename,
                        "size": size,
                    }
                if not any(user == res.username for _, user in entry["cands"]):
                    entry["cands"].append((rank, res.username))
        entries = []
        for entry in best.values():
            cands = sorted(
                entry["cands"], key=lambda c: (-c[0][0], -c[0][1], c[0][2])
            )
            entry["users"] = [user for _, user in cands]
            entry["rank"] = cands[0][0]
            entries.append(entry)
        entries.sort(key=lambda e: (-e["rank"][0], -e["rank"][1], e["rank"][2], e["size"]))
        base = base_url(self.cfg)
        songs, registry = [], {}
        for entry in entries:
            if len(songs) >= limit:
                break
            users = entry["users"]
            rid = result_id(users[0], entry["file"])
            title, artist = title_from_path(entry["file"])
            registry[rid] = {
                "u": users[0],
                "alts": users[1:6],
                "f": entry["file"],
                "s": entry["size"],
                "e": ext_of(entry["file"]),
            }
            songs.append(
                {
                    "id": rid,
                    "title": title,
                    "webpage_url": f"{base}/play/{rid}",
                    "uploader": artist,
                    "duration": None,
                    "origin": "Soulseek",
                }
            )
        if registry:
            self.registry.update(registry)
            if len(self.registry) > 5000:
                keys = list(self.registry)[-2500:]
                self.registry = {k: self.registry[k] for k in keys}
            try:
                save_registry(self.registry)
            except Exception as exc:
                log(f"registry save failed: {exc}")
        return songs

    def _claim_stream(self, rid: str, writer, user_agent: str | None) -> dict | None:
        entry = {"rid": rid, "writer": writer, "ua": user_agent or "", "evict": False}
        holder = self._stream_owner.get(rid)
        if holder is not None:
            if "mpv" in entry["ua"].lower():
                holder["evict"] = True
                log(f"{rid}: playback client took over from {holder['ua']!r}")
            else:
                log(f"{rid}: refused second reader ua={entry['ua']!r}")
                return None
        self._stream_owner[rid] = entry
        return entry

    async def _handle_play(
        self, writer, rid: str, range_header: str | None, head_only: bool,
        user_agent: str | None = None,
    ) -> None:
        self.touch()
        self.active_streams += 1
        entry = None
        try:
            if head_only:
                await self._play_inner(writer, rid, range_header, head_only, None)
                return
            if self.fifo_mode:
                entry = self._claim_stream(rid, writer, user_agent)
                if entry is None:
                    await self._send_json(
                        writer,
                        {"error": "track is already being streamed"},
                        status="409 Conflict",
                    )
                    return
            await self._play_inner(writer, rid, range_header, head_only, entry)
        finally:
            self.active_streams -= 1
            if entry is not None and self._stream_owner.get(rid) is entry:
                del self._stream_owner[rid]

    def candidates(self, rec: dict) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for user in [rec.get("u"), *rec.get("alts", [])]:
            if user and user not in seen:
                seen.add(user)
                out.append(user)
        return out[:6]

    async def start_transfer(self, user: str, rec: dict):
        import asyncio

        from aioslsk.transfer.model import TransferDirection
        from aioslsk.transfer.state import TransferState

        failed = {TransferState.FAILED, TransferState.ABORTED}
        transfer = self.client.transfers.find_transfer(
            user, rec["f"], TransferDirection.DOWNLOAD
        )
        if transfer is not None and self.fifo_mode and transfer.state.VALUE in (
            TransferState.COMPLETE,
            TransferState.FAILED,
            TransferState.ABORTED,
            TransferState.INCOMPLETE,
        ):
            try:
                prev_state = transfer.state.VALUE.name
                await self.client.transfers.remove(transfer)
                log(f"{user}: {prev_state} transfer reset (fifo keeps no copy)")
                transfer = None
            except Exception as exc:
                log(f"{user}: could not reset {transfer.state.VALUE.name} transfer: {exc}")
        if transfer is None:
            try:
                transfer = await self.client.transfers.download(user, rec["f"])
                log(f"download queued: {rec['f']} from {user}")
            except Exception as exc:
                log(f"download request to {user} failed: {exc}")
                return None
        if transfer.state.VALUE in failed:
            log(f"{user}: earlier attempt already failed ({transfer.fail_reason})")
            return None
        deadline = time.monotonic() + 15.0
        while transfer.local_path is None and time.monotonic() < deadline:
            if transfer.state.VALUE in failed:
                log(f"{user}: transfer failed ({transfer.fail_reason})")
                return None
            await asyncio.sleep(0.1)
        if transfer.state.VALUE in failed:
            log(f"{user}: transfer failed ({transfer.fail_reason})")
            return None
        return transfer

    async def _play_inner(
        self, writer, rid: str, range_header: str | None, head_only: bool,
        owner: dict | None = None,
    ) -> None:
        from aioslsk.transfer.state import TransferState

        rec = self.registry.get(rid)
        if not rec:
            await self._send_json(
                writer, {"error": "unknown track"}, status="404 Not Found"
            )
            return

        size = int(rec.get("s") or 0)
        deadline = time.monotonic() + 60.0
        last_err = "no peers known for this track"
        for user in self.candidates(rec):
            transfer = await self.start_transfer(user, rec)
            if transfer is None:
                last_err = f"transfer with {user} failed"
                continue
            path = transfer.local_path
            if path is None:
                if self.fifo_mode:
                    log(f"{user}: download not started, trying next source")
                    last_err = f"{user} never started downloading"
                    continue
                path = self.fallback_path(rec)
            if self.fifo_mode:
                offset, head_sent = await self.stream_fifo(
                    writer, path, transfer, size, head_only, deadline, owner
                )
            else:
                offset, head_sent = await self.stream_file(
                    writer, path, transfer, size, range_header, head_only, deadline
                )
            if offset < 0:
                return
            if offset > 0 or head_sent:
                self.touch()
                return
            last_err = f"{user} delivered no data"
            log(f"{rid}: {last_err} ({rec['f']})")
        await self._send_json(
            writer,
            {"error": f"all sources failed: {last_err}"},
            status="502 Bad Gateway",
        )

    def fallback_path(self, rec: dict) -> str:
        parts = remote_path_parts(rec["f"])
        return os.path.join(self.cfg["download_dir"], *parts) if parts else \
            os.path.join(self.cfg["download_dir"], os.path.basename(rec["f"]))

    @staticmethod
    def content_type(path: str) -> str:
        ext = Path(path).suffix.lstrip(".").lower()
        return {
            "mp3": "audio/mpeg",
            "flac": "audio/flac",
            "ogg": "audio/ogg",
            "oga": "audio/ogg",
            "opus": "audio/ogg",
            "m4a": "audio/mp4",
            "aac": "audio/aac",
            "wav": "audio/wav",
            "wma": "audio/x-ms-wma",
            "ape": "audio/ape",
            "mpc": "audio/musepack",
            "mp4": "audio/mp4",
            "mka": "audio/x-matroska",
            "aiff": "audio/aiff",
            "aif": "audio/aiff",
            "wv": "audio/x-wavpack",
            "ac3": "audio/ac3",
        }.get(ext, "application/octet-stream")

    @staticmethod
    def build_response(size: int, range_header, complete: bool):
        offset, status, extra = 0, "200 OK", []
        length = size if size > 0 else None
        if complete and range_header:
            m = re.match(r"bytes=(\d*)-(\d*)", range_header)
            if m:
                start = int(m.group(1) or 0)
                end = int(m.group(2)) if m.group(2) else size - 1
                end = min(end, size - 1)
                if start > end or start >= size:
                    return (0, None, [], 0)
                offset = start
                status = "206 Partial Content"
                extra = [("Content-Range", f"bytes {start}-{end}/{size}")]
                length = end - start + 1
        return (offset, status, extra, length)

    async def stream_file(
        self, writer, path: str, transfer, size: int, range_header,
        head_only: bool, deadline: float,
    ) -> tuple[int, bool]:
        import asyncio

        from aioslsk.transfer.state import TransferState

        def file_size() -> int:
            try:
                return os.path.getsize(path)
            except OSError:
                return 0

        complete = size > 0 and file_size() >= size
        offset, status, extra, length = self.build_response(
            size, range_header, complete
        )
        if status is None:
            writer.write(
                (
                    f"HTTP/1.1 416 Range Not Satisfiable\r\n"
                    f"Content-Range: bytes */{size}\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("ascii")
            )
            await writer.drain()
            return (0, True)

        header_lines = [
            f"HTTP/1.1 {status}",
            f"Content-Type: {self.content_type(path)}",
            "Connection: close",
        ]
        if complete:
            header_lines.append("Accept-Ranges: bytes")
        if length is not None:
            header_lines.append(f"Content-Length: {length}")
        for key, value in extra:
            header_lines.append(f"{key}: {value}")
        head_bytes = ("\r\n".join(header_lines) + "\r\n\r\n").encode("ascii")

        if head_only:
            writer.write(head_bytes)
            await writer.drain()
            return (0, True)

        failed = {
            TransferState.FAILED,
            TransferState.ABORTED,
            TransferState.PAUSED,
        }
        started = time.monotonic()
        head_sent = False
        while True:
            current = file_size()
            if current > offset:
                with open(path, "rb") as handle:
                    handle.seek(offset)
                    chunk = handle.read(min(256 * 1024, current - offset))
                if chunk:
                    if not head_sent:
                        writer.write(head_bytes)
                        head_sent = True
                    writer.write(chunk)
                    await writer.drain()
                    offset += len(chunk)
                    self.touch()
                    continue
            state = transfer.state.VALUE
            if state in failed:
                log(
                    f"transfer {state.name} ({transfer.fail_reason}) "
                    f"after {offset} bytes: {path}"
                )
                return (offset, head_sent)
            if state == TransferState.COMPLETE and current <= offset:
                return (offset, head_sent)
            if size > 0 and offset >= size:
                return (offset, head_sent)
            if not head_sent and time.monotonic() > deadline:
                log(f"no data before deadline: {path}")
                return (0, False)
            if time.monotonic() - started > 3600:
                log(f"stream timeout after {offset} bytes: {path}")
                return (offset, head_sent)
            await asyncio.sleep(0.2)

    async def stream_fifo(
        self, writer, path: str, transfer, size: int,
        head_only: bool, deadline: float, owner: dict | None = None,
    ) -> tuple[int, bool]:
        import asyncio

        from aioslsk.transfer.state import TransferState

        length = None
        if transfer.filesize:
            length = int(transfer.filesize)
        elif size > 0:
            length = size

        header_lines = [
            "HTTP/1.1 200 OK",
            f"Content-Type: {self.content_type(path)}",
            "Connection: close",
        ]
        if length is not None:
            header_lines.append(f"Content-Length: {length}")
        head_bytes = ("\r\n".join(header_lines) + "\r\n\r\n").encode("ascii")

        if head_only:
            writer.write(head_bytes)
            await writer.drain()
            return (0, True)

        fd = None
        while fd is None:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except FileNotFoundError:
                if time.monotonic() > deadline:
                    log(f"fifo never appeared: {path}")
                    return (0, False)
                await asyncio.sleep(0.1)
            except OSError as exc:
                log(f"fifo open {path}: {exc}")
                return (0, False)

        try:
            import fcntl

            fcntl.fcntl(fd, fcntl.F_SETPIPE_SZ, 1024 * 1024)
        except Exception:
            pass

        failed = {
            TransferState.FAILED,
            TransferState.ABORTED,
            TransferState.PAUSED,
        }
        started = time.monotonic()
        head_sent = False
        offset = 0
        try:
            while True:
                if owner is not None and owner.get("evict"):
                    log(f"{owner.get('rid')}: stream handed over after {offset} bytes")
                    return (-1, head_sent)
                if writer.is_closing():
                    return (-1, head_sent)
                try:
                    data = os.read(fd, 64 * 1024)
                except BlockingIOError:
                    data = None
                except OSError as exc:
                    log(f"fifo read {path}: {exc}")
                    data = b""
                if data:
                    if not head_sent:
                        writer.write(head_bytes)
                        head_sent = True
                    writer.write(data)
                    await writer.drain()
                    offset += len(data)
                    self.touch()
                    continue
                state = transfer.state.VALUE
                if state in failed:
                    log(
                        f"transfer {state.name} ({transfer.fail_reason}) "
                        f"after {offset} bytes: {path}"
                    )
                    return (offset, head_sent)
                if state == TransferState.COMPLETE:
                    return (offset, head_sent)
                if length is not None and offset >= length:
                    return (offset, head_sent)
                if not head_sent and time.monotonic() > deadline:
                    log(f"no data before deadline: {path}")
                    return (0, False)
                if time.monotonic() - started > 3600:
                    log(f"stream timeout after {offset} bytes: {path}")
                    return (offset, head_sent)
                await asyncio.sleep(0.05)
        finally:
            try:
                os.close(fd)
            except OSError:
                pass


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "--daemon":
        import asyncio

        try:
            return asyncio.run(run_daemon())
        except KeyboardInterrupt:
            return 0
    if not args:
        print("usage: soulseek.py QUERY LIMIT | --daemon", file=sys.stderr)
        return 2
    query = args[0]
    try:
        limit = int(args[1]) if len(args) > 1 else 20
    except ValueError:
        limit = 20
    cmd_search(query, max(1, limit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
