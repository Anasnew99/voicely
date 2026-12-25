"""Owns the speech-to-text worker: starts it, falls back to CPU, unloads it."""
import asyncio
import json
import logging
import os
import sys
import sysconfig
from pathlib import Path

from .config import DATA_DIR

log = logging.getLogger("voicely.speech")
MODEL_DIR = DATA_DIR / "models/large-v3-turbo"


class SpeechError(Exception):
    pass


def _worker_env():
    # The NVIDIA pip packages keep their libraries where the loader won't look.
    env = dict(os.environ)
    nvidia = Path(sysconfig.get_paths()["purelib"]) / "nvidia"
    paths = [str(p) for p in nvidia.glob("*/lib")]
    if env.get("LD_LIBRARY_PATH"):
        paths.append(env["LD_LIBRARY_PATH"])
    env["LD_LIBRARY_PATH"] = ":".join(paths)
    env["HF_HUB_OFFLINE"] = "1"
    return env


class Speech:
    def __init__(self):
        self._proc = None
        self.device = None          # "cuda" or "cpu" while loaded
        self._lock = asyncio.Lock()
        self._idle = None

    async def _spawn(self, device):
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "voicely.worker", str(MODEL_DIR), device,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            env=_worker_env(), cwd=Path(__file__).parent.parent, limit=2**22,
        )
        self._proc, self.device = proc, device
        message = await self._read(120)
        if "error" in message:
            await self._kill()
            raise SpeechError(message["error"])
        log.info("speech model loaded on %s", device)

    async def _read(self, timeout):
        try:
            line = await asyncio.wait_for(self._proc.stdout.readline(), timeout)
        except asyncio.TimeoutError:
            return {"error": "speech engine timed out"}
        return json.loads(line) if line else {"error": "speech engine stopped unexpectedly"}

    async def _kill(self):
        proc, self._proc, self.device = self._proc, None, None
        if proc:
            if proc.returncode is None:
                proc.kill()
            await proc.wait()

    async def _ensure(self, setting):
        if self._proc and self._proc.returncode is None:
            if setting == "auto" or (setting == "gpu") == (self.device == "cuda"):
                return
        await self._kill()
        if setting != "cpu":
            try:
                return await self._spawn("cuda")
            except SpeechError as e:
                if setting == "gpu":
                    raise
                log.warning("GPU unavailable, using CPU: %s", e)
        await self._spawn("cpu")

    async def preload(self, config):
        async with self._lock:
            await self._ensure(config.device)

    async def transcribe(self, pcm, config):
        async with self._lock:
            try:
                await self._ensure(config.device)
                result = await self._request(pcm, config)
                if "error" in result and self.device == "cuda" and config.device == "auto":
                    log.warning("GPU failed, retrying on CPU: %s", result["error"])
                    await self._kill()
                    await self._spawn("cpu")
                    result = await self._request(pcm, config)
                if "error" in result:
                    await self._kill()
                    raise SpeechError(result["error"])
                return result["text"]
            except asyncio.CancelledError:
                # A reply nobody reads would be taken for the next one's.
                await self._kill()
                raise

    async def _request(self, pcm, config):
        header = {"bytes": len(pcm), "languages": config.languages,
                  "vocabulary": config.vocabulary}
        try:
            self._proc.stdin.write(json.dumps(header).encode() + b"\n" + pcm)
            await self._proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            return {"error": "speech engine stopped unexpectedly"}
        seconds = len(pcm) / 32000
        return await self._read(30 + seconds * 3)

    def keep_loaded(self):
        if self._idle:
            self._idle.cancel()
            self._idle = None

    def unload_after(self, minutes):
        self.keep_loaded()
        loop = asyncio.get_running_loop()
        self._idle = loop.call_later(minutes * 60, lambda: loop.create_task(self.unload()))

    async def unload(self):
        self.keep_loaded()
        async with self._lock:
            if self._proc:
                log.info("speech model unloaded")
            await self._kill()
