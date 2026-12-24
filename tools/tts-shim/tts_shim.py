#!/usr/bin/env python3
"""OpenAI-compatible text-to-speech on top of the museai video route.

POST /v1/audio/speech {"input": "...", "voice": "alloy"} -> audio/wav (mono, 24 kHz).

muse.ai has no speech endpoint, so each request renders a short still video in which a narrator
reads the text, then ffmpeg keeps only the audio and trims leading/trailing silence. Results are
cached on disk by (voice, text), so a retried batch costs nothing.

Stdlib only; needs ffmpeg on PATH and a running museai gateway. See tools/tts-shim/README.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# One fixed persona per voice: the video model invents a new narrator for every clip, so a vague
# "a British man" sounds like a different person each time. Name, age, accent and timbre pin it down.
VOICES = {
    "alloy": "Clare, a calm British woman in her forties with a soft, mid-pitched Southern English voice",
    "echo": "Daniel, a calm British man in his thirties with a clear, mid-pitched Southern English voice",
    "fable": "Helen, a warm British woman in her fifties with a gentle, slightly low Southern English voice",
    "onyx": "James, a British man in his fifties with a deep, steady, resonant Southern English voice",
    "nova": "Amy, a bright British woman in her twenties with a light, lively Southern English voice",
    "shimmer": "Sophie, a friendly British woman in her thirties with a smooth, mid-pitched English voice",
    "coral": "Emma, a calm American woman in her forties with a soft, mid-pitched General American voice",
    "maya": "Maya, an upbeat American woman in her early twenties with a bright, youthful, energetic voice and a clear General American accent, smiling and lively but never shouting",
    "zoe": "Zoe, a cheerful American college student, a woman aged twenty, with a light, playful, lively voice and a Californian accent, smiling and lively but never shouting",
    "jake": "Jake, an enthusiastic American man in his early twenties with a light, friendly, youthful voice and a clear General American accent, smiling and lively but never shouting",
}
WORDS = "words"
DONE = ("succeeded", "completed")
FINAL = (*DONE, "failed", "error", "cancelled")
# Trim leading and trailing silence only. silenceremove's stop_periods cuts at the first pause
# inside the clip too (a 0.8 s pause between sentences dropped everything after it), so the
# trailing edge is trimmed as a leading edge of the reversed audio.
_TRIM = "silenceremove=start_periods=1:start_threshold=-45dB"
SILENCE = f"{_TRIM},areverse,{_TRIM},areverse"


def video_seconds(text: str) -> int:
    """Clip length for a script: ~2.3 words/s plus slack, clamped to 5..60 s."""
    return min(60, max(5, int(len(text.split()) / 2.3) + 4))


def words_seconds(text: str) -> int:
    """Clip length for a word list: each item gets its reading plus about a second of silence."""
    items = [item for item in text.split(".") if item.strip()]
    return min(60, max(5, 2 + round(len(items) * 1.8)))


def build_prompt(text: str, voice: str, style: str = "") -> str:
    speaker = VOICES.get(voice, VOICES["alloy"])
    if style == WORDS:
        return (
            f"A plain still scene in a soundproof recording booth. {speaker} reads this vocabulary "
            f"list for a pronunciation dictionary: each word exactly once, in order, clearly, at a "
            f"natural pace, with one full second of complete silence after every word. Only the "
            f"voice is heard: no music, no background noise, no room tone, no breathing, no extra "
            f'words: "{text}"'
        )
    return (
        f"A plain still scene. {speaker} speaks this script exactly, word for word, at a steady, "
        f"natural conversational pace, with natural pauses between sentences, no music, no extra "
        f'words, no added sentences: "{text}"'
    )


def cache_path(cache_dir: Path, text: str, voice: str, seed: int = 0, style: str = "") -> Path:
    """Seed 0 keeps the original key, so existing caches stay valid; a seed > 0 is a retake."""
    key = f"{voice}|{text}" if not seed else f"{voice}|{text}|{seed}"
    if style:
        key = f"{style}|{key}"
    digest = hashlib.sha256(key.encode()).hexdigest()[:24]
    return cache_dir / f"{digest}.wav"


class Synth:
    def __init__(
        self,
        gateway: str,
        api_key: str,
        cache_dir: Path,
        concurrency: int = 3,
        poll_seconds: float = 5,
        retry_seconds: float = 20,
        attempts: int = 6,
    ):
        self.gateway = gateway.rstrip("/")
        self.headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self.cache_dir = cache_dir
        self.sem = threading.Semaphore(concurrency)  # one render per muse account
        self.poll_seconds = poll_seconds
        self.retry_seconds = retry_seconds
        self.attempts = attempts
        cache_dir.mkdir(parents=True, exist_ok=True)

    def _call(self, path: str, body: dict | None = None, headers: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.gateway + path, data=data, headers={**self.headers, **(headers or {})}
        )
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)

    def speech(self, text: str, voice: str = "alloy", seed: int = 0, style: str = "") -> bytes:
        """``seed`` > 0 asks for a new take (the client rejected an earlier one in its QC)."""
        path = cache_path(self.cache_dir, text, voice, seed, style)
        if path.exists():
            return path.read_bytes()
        last: Exception | None = None
        for _ in range(self.attempts):
            try:
                wav = self.render(text, voice, retake=seed > 0, style=style)
            except Exception as e:  # noqa: BLE001 - retried, then re-raised
                last = e
                print(f"tts-shim: render failed, retrying: {e!r}", file=sys.stderr, flush=True)
                time.sleep(self.retry_seconds)
                continue
            path.write_bytes(wav)
            return wav
        assert last is not None
        raise last

    def render(self, text: str, voice: str, retake: bool = False, style: str = "") -> bytes:
        seconds = words_seconds(text) if style == WORDS else video_seconds(text)
        body = {"prompt": build_prompt(text, voice, style), "duration": seconds}
        # The gateway hands back the finished clip of an identical request for an hour; a retake
        # must be a new render.
        headers = {"X-Muse-Retake": "1"} if retake else None
        with self.sem:
            video = None
            for _ in range(3):
                task = self._call("/v1/videos", body, headers)
                for _ in range(180):
                    time.sleep(self.poll_seconds)
                    video = self._call(f"/v1/videos/{task['id']}")
                    if video["status"] in FINAL:
                        break
                if video and video["status"] in DONE:
                    break
            else:
                raise RuntimeError("video render failed 3 times")
            req = urllib.request.Request(video["result"]["url"], headers=self.headers)
            with urllib.request.urlopen(req, timeout=120) as r:
                mp4 = r.read()
        return extract_audio(mp4)


def extract_audio(mp4: bytes) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d, "v.mp4"), Path(d, "a.wav")
        src.write_bytes(mp4)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(src),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "24000",
                "-af",
                SILENCE,
                str(dst),
            ],
            check=True,
        )
        return dst.read_bytes()


def make_handler(synth: Synth) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.rstrip("/") != "/v1/models":
                self.send_error(404)
                return
            self._json(200, {"object": "list", "data": [{"id": "muse-tts", "object": "model"}]})

        def do_POST(self):
            if self.path.rstrip("/") != "/v1/audio/speech":
                self.send_error(404)
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                text = body["input"]
                seed = int(body.get("seed") or 0)
                voice = str(body.get("voice") or "alloy")
                style = WORDS if body.get("style") == WORDS else ""
            except (ValueError, KeyError, TypeError):
                self._json(400, {"error": {"message": "body needs JSON with 'input'"}})
                return
            try:
                wav = synth.speech(text, voice, seed, style)
            except Exception as e:  # noqa: BLE001 - reported to the client
                self._json(502, {"error": {"message": str(e)[:200]}})
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            # The voice that really spoke: an unknown name falls back to alloy (British), and a
            # client that asked for an American voice must be able to refuse that.
            self.send_header("X-Muse-Voice", voice if voice in VOICES else "alloy")
            self.send_header("Content-Length", str(len(wav)))
            self.end_headers()
            self.wfile.write(wav)

        def _json(self, code: int, obj: dict) -> None:
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    return Handler


def read_api_key(key_file: Path) -> str:
    key = os.environ.get("MUSE_TTS_API_KEY", "").strip()
    if key:
        return key
    if not key_file.exists():
        sys.exit(f"tts-shim: no API key: set MUSE_TTS_API_KEY or create {key_file}")
    return key_file.read_text().strip()


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--gateway", default=os.environ.get("MUSE_TTS_GATEWAY", "http://127.0.0.1:18610")
    )
    p.add_argument("--key-file", type=Path, default=REPO / "data" / "api_key")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.environ.get("MUSE_TTS_PORT", "18620")))
    p.add_argument(
        "--concurrency",
        type=int,
        default=int(os.environ.get("MUSE_TTS_CONCURRENCY", "3")),
        help="parallel renders; one per muse account in the pool",
    )
    p.add_argument(
        "--cache-dir",
        type=Path,
        default=Path(os.environ.get("MUSE_TTS_CACHE", Path.home() / ".cache" / "museai-tts")),
    )
    a = p.parse_args(argv)
    synth = Synth(a.gateway, read_api_key(a.key_file), a.cache_dir, a.concurrency)
    print(f"tts-shim: http://{a.host}:{a.port}/v1/audio/speech -> {a.gateway}", flush=True)
    ThreadingHTTPServer((a.host, a.port), make_handler(synth)).serve_forever()


if __name__ == "__main__":
    main()
