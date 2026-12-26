"""Cleans up text on this computer with S1-mini by Superwhisper.

llama.cpp runs the model on the CPU, so the GPU stays free for Whisper. It
listens on a socket file that only this user can open, not on a network port.
"""
import asyncio
import logging
import os
import re
import tempfile
import textwrap

import httpx2

from .config import DATA_DIR
from .polish import PolishError

log = logging.getLogger("voicely.local")
SERVER = DATA_DIR / "llama.cpp/llama-server"
MODEL = DATA_DIR / "models/s1-mini/s1-mini-q4_k_m.gguf"

# The model was trained on exactly this prompt; other wording breaks it.
SYSTEM = (
    "You are a text normalizer for speech-to-text transcripts. The input begins "
    "with a control line specifying the styling, structure, and context settings; "
    "clean the transcript to match those settings and output only the cleaned text."
)
CHUNK = 1500  # characters; the model is made for short passages


def installed():
    return SERVER.exists() and MODEL.exists()


def split(text, limit=CHUNK):
    """Break long text into passages, between sentences where possible."""
    chunks = [""]
    for sentence in re.findall(r".+?(?:[.!?]\s+|$)", text, re.S):
        for piece in [sentence] if len(sentence) <= limit else textwrap.wrap(sentence, limit):
            if chunks[-1] and len(chunks[-1]) + len(piece) > limit:
                chunks.append("")
            chunks[-1] += piece
    return [c.strip() for c in chunks if c.strip()]


class LocalModel:
    """Owns the llama.cpp process."""

    def __init__(self):
        self._proc = self._client = self._dir = None
        self._lock = asyncio.Lock()

    async def start(self):
        async with self._lock:
            if self._proc and self._proc.returncode is None:
                return
            await self._stop()
            try:
                await asyncio.wait_for(self._launch(), 20)
            except (OSError, asyncio.TimeoutError) as e:
                await self._stop()
                log.error("local model didn't start: %s", e or "timed out")
                raise PolishError("The local model didn't start")
            except asyncio.CancelledError:
                await self._stop()
                raise
            log.info("local model loaded")

    async def _launch(self):
        self._dir = tempfile.TemporaryDirectory(
            prefix="voicely-", dir=os.environ.get("XDG_RUNTIME_DIR"))
        path = f"{self._dir.name}/llama.sock"
        self._proc = await asyncio.create_subprocess_exec(
            SERVER, "--model", MODEL, "--host", path, "--device", "none",
            "--threads", str(min(6, os.cpu_count() or 4)), "--ctx-size", "2048",
            "--parallel", "1", "--no-repack", "--jinja",
            "--chat-template-kwargs", '{"enable_thinking":false}',
            "--no-ui", "--no-slots", "--offline", "--log-disable",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL)
        self._client = httpx2.AsyncClient(
            transport=httpx2.AsyncHTTPTransport(uds=path), base_url="http://voicely")
        while True:
            if self._proc.returncode is not None:
                raise OSError(f"it exited with status {self._proc.returncode}")
            try:
                if (await self._client.get("/health")).status_code == 200:
                    return
            except httpx2.TransportError:
                pass
            await asyncio.sleep(0.05)

    async def clean(self, text, structure):
        """Clean one passage. The result is empty if it was only filler."""
        try:
            response = await self._client.post("/v1/chat/completions", json={
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content":
                        f"[Styling: semi-formal] [Structure: {structure}] [Context: general]\n{text}"},
                ],
                "temperature": 0,
                "max_tokens": len(text) // 2 + 64,
            }, timeout=30)
            response.raise_for_status()
            choice = response.json()["choices"][0]
        except (httpx2.HTTPError, ValueError, LookupError) as e:
            log.error("local model: %s", type(e).__name__)
            raise PolishError("The local model failed")
        if choice["finish_reason"] != "stop":
            raise PolishError("The local model stopped early")
        return choice["message"]["content"].strip()

    async def _stop(self):
        if self._client:
            await self._client.aclose()
        if self._proc:
            if self._proc.returncode is None:
                self._proc.kill()
            await self._proc.wait()
        if self._dir:
            self._dir.cleanup()
        self._proc = self._client = self._dir = None

    async def unload(self):
        async with self._lock:
            await self._stop()


class LocalPolisher:
    def __init__(self, model):
        self._model = model
        self._start = asyncio.create_task(model.start())

    async def polish(self, raw, app):
        await self._start
        structure = "lists" if re.search(r"\bbullet points?\b", raw, re.I) else "prose"
        cleaned = []
        for chunk in split(raw):
            text = await self._model.clean(chunk, structure)
            # Losing most of a passage is a mistake, unless it was only "um"s.
            if len(chunk.split()) > 6 and len(text) < len(chunk) / 5:
                raise PolishError("The local model's reply looked wrong")
            if len(text) > len(chunk) * 2 + 40:
                raise PolishError("The local model's reply looked wrong")
            cleaned.append(text)
        return " ".join(c for c in cleaned if c)

    async def close(self):
        await asyncio.gather(self._start, return_exceptions=True)
