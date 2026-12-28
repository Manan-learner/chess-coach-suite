"""Persistent warm Antigravity (`agy`) CLI backend for fast in-browser Explain Why + chat.

Keeps ONE long-lived `agy --input-format stream-json --output-format stream-json` process warm
in the background (started lazily or pre-warmed at server boot). Because startup & MCP loading
happen once instead of on every click — and Gemini KV-caches the system prompt — Explain Why
drops from ~40s (cold start) down to ~2–5s per explanation at $0 extra API cost and 0% local GPU load.
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

NAME = "Antigravity (Gemini · Warm)"
NOTE = "no extra API cost · persistent warm worker"

DEFAULT_TIMEOUT = 120
DEFAULT_MODEL = os.environ.get("CHESS_AGY_MODEL", "Gemini Neon (Low)")
_MAX_TURNS_PER_WORKER = 20  # Recycle worker periodically so chat history never bloats

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

_SYSTEM_PRIMER = (
    "You are an in-browser chess coach. From now on, every message I send is a self-contained "
    "chess explanation or coaching question containing all engine facts. Answer ONLY from the "
    "position and engine facts provided in each message. Do NOT run commands, do NOT read files, "
    "and do NOT call any tools or MCP servers. Be crisp, encouraging, and practical. "
    "Reply with ONLY the word READY."
)


class AgyError(Exception):
    """Raised when the persistent `agy` CLI worker cannot complete a request."""


def find_binary() -> str | None:
    found = shutil.which("agy")
    if found:
        return found
    candidate = os.path.join(os.environ.get("LOCALAPPDATA", ""), "agy", "bin", "agy.exe")
    return candidate if os.path.isfile(candidate) else None


def is_enabled() -> bool:
    flag = os.environ.get("CHESS_USE_AGY", "1").strip().lower()
    return flag not in ("0", "false", "no", "off") and bool(find_binary())


def status() -> dict:
    ok = bool(find_binary())
    return {
        "ok": ok,
        "detail": f"Antigravity Warm ({DEFAULT_MODEL})",
        "hint": "Sign in to Antigravity (`agy`) or switch providers in Settings.",
    }


class _WarmWorker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._turns = 0
        self._conv_id: str | None = None

    def _stop_unlocked(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except OSError:
                pass
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None
        self._turns = 0
        self._conv_id = None

    def shutdown(self) -> None:
        with self._lock:
            self._stop_unlocked()

    def _send_turn_unlocked(self, prompt: str, timeout: int) -> dict:
        assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None
        payload = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False)
        self._proc.stdin.write(payload + "\n")
        self._proc.stdin.flush()

        # Read NDJSON events until `event == "result"` (with timeout guard via helper thread)
        result_box: list[dict | None] = [None]
        err_box: list[str | None] = [None]

        def _reader() -> None:
            try:
                while True:
                    line = self._proc.stdout.readline()  # type: ignore[union-attr]
                    if not line:
                        err_box[0] = "Antigravity stream closed unexpectedly."
                        return
                    s = line.strip()
                    if not s or not s.startswith("{"):
                        continue
                    try:
                        ev = json.loads(s)
                    except json.JSONDecodeError:
                        continue
                    if ev.get("event") == "init":
                        cid = ev.get("conversation_id")
                        if cid:
                            self._conv_id = cid
                    elif ev.get("event") == "result":
                        result_box[0] = ev.get("result") or ev
                        return
            except Exception as exc:
                err_box[0] = str(exc)

        t = threading.Thread(target=_reader, daemon=True)
        t.start()
        t.join(timeout=timeout)
        if t.is_alive():
            self._stop_unlocked()
            raise AgyError(f"Antigravity timed out after {timeout}s.")
        if err_box[0] or result_box[0] is None:
            self._stop_unlocked()
            raise AgyError(err_box[0] or "Antigravity returned no result.")

        res = result_box[0]
        if res.get("status") != "SUCCESS":
            msg = (res.get("error") or "Antigravity turn failed").strip()[:240]
            self._stop_unlocked()
            raise AgyError(msg)

        self._turns += 1
        cid = res.get("conversation_id") or self._conv_id
        self._conv_id = cid
        return {"answer": (res.get("response") or "").strip(), "session_id": cid}

    def _ensure_started_unlocked(self, timeout: int) -> None:
        if self._proc is not None and self._proc.poll() is None and self._turns < _MAX_TURNS_PER_WORKER:
            return
        self._stop_unlocked()
        binary = find_binary()
        if not binary:
            raise AgyError("The `agy` CLI was not found on this machine.")

        workdir = os.path.join(tempfile.gettempdir(), "chess-review-agy")
        os.makedirs(workdir, exist_ok=True)
        cmd = [
            binary,
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--disable-slash-commands",
            "--model", DEFAULT_MODEL,
        ]
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=workdir,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=_NO_WINDOW,
            )
        except OSError as exc:
            raise AgyError(f"Could not launch Antigravity worker: {exc}") from exc

        # Prime the warm worker once so subsequent Explain Why turns reuse KV cache
        self._send_turn_unlocked(_SYSTEM_PRIMER, timeout=timeout)

    def ask(self, prompt: str, timeout: int = DEFAULT_TIMEOUT) -> dict:
        with self._lock:
            self._ensure_started_unlocked(timeout)
            try:
                res = self._send_turn_unlocked(prompt, timeout)
            except AgyError:
                # One clean respawn retry if the persistent worker dropped between requests
                self._stop_unlocked()
                self._ensure_started_unlocked(timeout)
                res = self._send_turn_unlocked(prompt, timeout)
            if not res["answer"]:
                raise AgyError("Antigravity returned an empty explanation.")
            return res

    def prewarm_async(self) -> None:
        def _bg() -> None:
            try:
                with self._lock:
                    self._ensure_started_unlocked(DEFAULT_TIMEOUT)
            except Exception:
                pass
        threading.Thread(target=_bg, name="agy-prewarm", daemon=True).start()


_WORKER = _WarmWorker()
atexit.register(_WORKER.shutdown)


def prewarm() -> None:
    if is_enabled():
        _WORKER.prewarm_async()


def complete(prompt: str) -> str:
    return _WORKER.ask(
        "Answer ONLY from the chess facts below (no tools, no files, concise coaching):\n\n" + prompt
    )["answer"]


def chat(prompt: str, *, session_id: str | None = None, chess_tools: bool = False) -> dict:
    prefix = "" if session_id else "New self-contained chess question (ignore earlier puzzles/games, no tools):\n\n"
    return _WORKER.ask(prefix + prompt)
