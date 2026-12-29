"""Turns speech into text with Cohere Transcribe 2 Nano, on the CPU."""
import asyncio
import base64
import io
import logging
import wave

from . import llama
from .config import DATA_DIR

log = logging.getLogger("voicely.nano")
MODEL_DIR = DATA_DIR / "models/cohere-transcribe-2-nano"
MODEL = MODEL_DIR / "cohere-transcribe-2.0-nano-Q8_0.gguf"
ENCODER = MODEL_DIR / "mmproj-cohere-transcribe-2.0-nano-Q8_0.gguf"
LANGUAGES = {"ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh"}
RATE = 16000
LIMIT = 30  # seconds at a time; the model refuses audio longer than about 35


def installed():
    return llama.SERVER.exists() and MODEL.exists() and ENCODER.exists()


def supports(config):
    """It doesn't say which language it heard, so it needs exactly one."""
    return len(config.languages) == 1 and config.languages[0] in LANGUAGES


def group(speech, limit=LIMIT * RATE):
    """Join neighbouring stretches of speech into pieces the model accepts."""
    pieces = []
    for start, end in speech:
        if pieces and end - pieces[-1][0] <= limit:
            pieces[-1][1] = end
        else:
            pieces.append([start, end])
    return pieces


def find_speech(pcm):
    """Return the pieces that hold speech. The model makes up words for silence."""
    import numpy as np
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    found = get_speech_timestamps(audio, VadOptions(
        min_silence_duration_ms=500, max_speech_duration_s=LIMIT - 2))
    return [pcm[start * 2:end * 2] for start, end in
            group([(s["start"], s["end"]) for s in found])]


def wav(pcm):
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(pcm)
    return out.getvalue()


class Nano:
    name = "Cohere Transcribe 2 Nano"
    device = "cpu"

    def __init__(self):
        self._server = llama.LlamaServer(self.name, "--model", MODEL, "--mmproj", ENCODER)

    @property
    def loaded(self):
        return self._server.running

    async def preload(self, config):
        await asyncio.gather(self._server.start(), asyncio.to_thread(find_speech, bytes(RATE)))

    async def transcribe(self, pcm, config):
        """Return (text, language). Raise LlamaError if it fails twice."""
        language = config.languages[0]
        pieces = await asyncio.to_thread(find_speech, pcm)
        try:
            texts = [await self._hear(piece, language) for piece in pieces]
        except llama.LlamaError:
            log.warning("restarting the model and trying again")
            await self._server.unload()
            texts = [await self._hear(piece, language) for piece in pieces]
        space = "" if language in ("ja", "zh") else " "
        return space.join(t for t in texts if t), language

    async def _hear(self, pcm, language):
        await self._server.start()
        audio = base64.b64encode(wav(pcm)).decode()
        text, finished = await self._server.ask([
            # "clean" leaves out "um" and repeated words.
            {"role": "system", "content": f"<|clean|><|{language}|>"},
            {"role": "user", "content": [
                {"type": "input_audio", "input_audio": {"data": audio, "format": "wav"}}]},
        ], max_tokens=800, timeout=60)
        if not finished:
            raise llama.LlamaError(f"{self.name} didn't stop")
        return text

    async def unload(self):
        await self._server.unload()
