"""Turns speech into text with the engine the settings name.

The other engine, if it is installed, steps in when that one fails or doesn't
know the language. Both run on this computer.
"""
import asyncio
import json
import logging
import os
import sys
import sysconfig
from pathlib import Path

from . import nano
from .config import DATA_DIR
from .llama import LlamaError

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


class Whisper:
    """Owns the worker: starts it, falls back to the CPU, unloads it."""

    name = "Whisper"

    def __init__(self):
        self._proc = None
        self.device = None          # "cuda" or "cpu" while loaded
        self._lock = asyncio.Lock()

    @property
    def loaded(self):
        return bool(self._proc) and self._proc.returncode is None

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
        if self.loaded:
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
        """Return (text, language)."""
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
                return result["text"], result["language"]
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

    async def unload(self):
        async with self._lock:
            if self._proc:
                log.info("speech model unloaded")
            await self._kill()


def usable(config):
    """Names of the engines that can take this dictation, the chosen one first."""
    if config.speech == "off":
        return []
    ready = {"cohere-nano": nano.installed() and nano.supports(config),
             "whisper": (MODEL_DIR / "model.bin").exists()}
    return sorted((name for name in ready if ready[name]), key=lambda n: n != config.speech)


class Speech:
    def __init__(self):
        self._engines = {"cohere-nano": nano.Nano(), "whisper": Whisper()}

    def check(self, config):
        """Raise SpeechError if nothing can turn this language into text."""
        if config.speech == "off":
            raise SpeechError("Dictation is off. Run: ./install.sh --speech cohere-nano")
        if not usable(config):
            if nano.installed():
                raise SpeechError("Your languages need Whisper. Run: ./install.sh --speech whisper")
            raise SpeechError("No speech model found. Run: ./install.sh")

    def describe(self, config):
        if config.speech == "off":
            return "off"
        for engine in self._engines.values():
            if engine.loaded:
                where = "GPU" if engine.device == "cuda" else "CPU"
                return f"{engine.name}, on the {where}"
        names = usable(config)
        return f"{self._engines[names[0]].name}, not loaded" if names else "not installed"

    async def preload(self, config):
        self.check(config)
        chosen, *_ = usable(config)
        await asyncio.gather(*(e.unload() for n, e in self._engines.items() if n != chosen))
        await self._engines[chosen].preload(config)

    async def transcribe(self, pcm, config):
        """Return (text, language, the engine used)."""
        self.check(config)
        for name in usable(config):
            engine = self._engines[name]
            try:
                text, language = await engine.transcribe(pcm, config)
                return text, language, f"{engine.name} on {engine.device}"
            except Exception as e:  # whatever went wrong, the other engine may manage
                known = isinstance(e, (SpeechError, LlamaError))
                failure = str(e) if known else f"{engine.name} failed"
                log.error("%s: %s", engine.name, e if known else type(e).__name__)
                await engine.unload()
        raise SpeechError(failure)

    async def unload(self):
        await asyncio.gather(*(e.unload() for e in self._engines.values()))
