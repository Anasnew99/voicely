"""Records the microphone as 16 kHz mono s16le, only between start and stop."""
import array
import asyncio
import json
import math
import os

RATE = 16000
CHUNK = RATE * 2 // 20              # 50 ms
MAX_BYTES = RATE * 2 * 60 * 10      # 10 minutes


class RecorderError(Exception):
    pass


def level(chunk):
    """Loudness from 0 to 1 on a scale that suits speech."""
    samples = array.array("h", chunk[: len(chunk) // 2 * 2])
    if not samples:
        return 0.0
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    if rms < 1:
        return 0.0
    return min(1.0, max(0.0, (20 * math.log10(rms / 32768) + 60) / 45))


def command(microphone):
    if test := os.environ.get("VOICELY_RECORD_COMMAND"):
        return json.loads(test)
    args = ["parecord", "--raw", f"--rate={RATE}", "--channels=1", "--format=s16le",
            "--latency-msec=40", "--client-name=Voicely", "--stream-name=Dictation"]
    return args + ([f"--device={microphone}"] if microphone else [])


class Recorder:
    def __init__(self, on_level, on_end):
        self._on_level, self._on_end = on_level, on_end
        self._audio = bytearray()
        self.peak = 0.0
        self._proc = self._task = None
        self._stopping = False

    async def start(self, microphone):
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *command(microphone), stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except FileNotFoundError:
            raise RecorderError("parecord is missing (install pulseaudio-utils)")
        self._task = asyncio.create_task(self._read())

    async def _read(self):
        full = False
        # Always read to the end: an undrained pipe would keep stop() waiting.
        while chunk := await self._proc.stdout.read(CHUNK):
            if full:
                continue
            self._audio += chunk
            loudness = level(chunk)
            self.peak = max(self.peak, loudness)
            if not self._stopping:
                self._on_level(loudness)
            if len(self._audio) >= MAX_BYTES:
                full = True
                self._on_end()
        if not self._stopping:
            self._on_end()  # the microphone went away; use what there is

    async def stop(self, tail=0.15):
        """Stop and return the audio. `tail` catches the end of the last word."""
        if not self._proc:
            return b""
        self._stopping = True
        if tail and self._proc.returncode is None:
            await asyncio.sleep(tail)
        if self._proc.returncode is None:
            self._proc.terminate()
        await self._task
        error = (await self._proc.stderr.read()).decode(errors="replace").strip()
        await self._proc.wait()
        if not self._audio and error:
            raise RecorderError("Microphone problem: " + error.splitlines()[-1])
        return bytes(self._audio[: len(self._audio) // 2 * 2])
