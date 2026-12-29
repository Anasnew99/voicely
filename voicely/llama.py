"""Runs one model in a llama.cpp process.

It uses the CPU, and listens on a socket file that only this user can open, not
on a network port. Its log is off, because it could hold what the user said.
"""
import asyncio
import logging
import os
import tempfile

import httpx2

from .config import DATA_DIR

log = logging.getLogger("voicely.llama")
SERVER = DATA_DIR / "llama.cpp/llama-server"


class LlamaError(Exception):
    pass


class LlamaServer:
    """Owns the process: started when needed, killed to free its memory."""

    def __init__(self, name, *arguments, patience=20):
        """patience is how many seconds it may take to start."""
        self.name = name
        self._patience = patience
        self._arguments = arguments
        self._proc = self._client = self._dir = None
        self._lock = asyncio.Lock()

    @property
    def running(self):
        return bool(self._proc) and self._proc.returncode is None

    async def start(self):
        """Raise LlamaError if it can't start."""
        async with self._lock:
            if self.running:
                return
            await self._stop()
            try:
                await asyncio.wait_for(self._launch(), self._patience)
            except (OSError, asyncio.TimeoutError) as e:
                await self._stop()
                log.error("%s didn't start: %s", self.name, e or "timed out")
                raise LlamaError(f"{self.name} didn't start") from e
            except asyncio.CancelledError:
                await self._stop()
                raise
            log.info("%s loaded", self.name)

    async def _launch(self):
        self._dir = tempfile.TemporaryDirectory(
            prefix="voicely-", dir=os.environ.get("XDG_RUNTIME_DIR"))
        path = f"{self._dir.name}/llama.sock"
        self._proc = await asyncio.create_subprocess_exec(
            SERVER, *self._arguments, "--host", path, "--device", "none",
            "--threads", str(min(6, os.cpu_count() or 4)), "--parallel", "1", "--jinja",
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

    async def ask(self, messages, max_tokens, timeout=30):
        """Return (text, whether it finished). Raise LlamaError if it fails."""
        try:
            response = await self._client.post("/v1/chat/completions", json={
                "messages": messages, "temperature": 0, "max_tokens": max_tokens,
            }, timeout=timeout)
            response.raise_for_status()
            choice = response.json()["choices"][0]
            return choice["message"]["content"].strip(), choice["finish_reason"] == "stop"
        except (httpx2.HTTPError, ValueError, LookupError, AttributeError) as e:
            log.error("%s: %s", self.name, type(e).__name__)  # the reply may hold speech
            raise LlamaError(f"{self.name} failed") from e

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
            if self._proc:
                log.info("%s unloaded", self.name)
            await self._stop()
