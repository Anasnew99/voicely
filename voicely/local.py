"""Cleans up text on this computer with S1-mini by Superwhisper.

It runs on the CPU, so the GPU stays free for Whisper.
"""
import asyncio
import re
import textwrap

from . import llama
from .config import DATA_DIR
from .polish import PolishError

MODEL = DATA_DIR / "models/s1-mini/s1-mini-q4_k_m.gguf"

# The model was trained on exactly this prompt; other wording breaks it.
SYSTEM = (
    "You are a text normalizer for speech-to-text transcripts. The input begins "
    "with a control line specifying the styling, structure, and context settings; "
    "clean the transcript to match those settings and output only the cleaned text."
)
CHUNK = 1500  # characters; the model is made for short passages


def installed():
    return llama.SERVER.exists() and MODEL.exists()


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
    def __init__(self):
        self._server = llama.LlamaServer(
            "S1-mini", "--model", MODEL, "--ctx-size", "2048", "--no-repack",
            "--chat-template-kwargs", '{"enable_thinking":false}')

    async def start(self):
        try:
            await self._server.start()
        except llama.LlamaError:
            raise PolishError("The local model didn't start")

    async def clean(self, text, structure):
        """Clean one passage. The result is empty if it was only filler."""
        try:
            cleaned, finished = await self._server.ask([
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content":
                    f"[Styling: semi-formal] [Structure: {structure}] [Context: general]\n{text}"},
            ], max_tokens=len(text) // 2 + 64)
        except llama.LlamaError:
            raise PolishError("The local model failed")
        if not finished:
            raise PolishError("The local model stopped early")
        return cleaned

    async def unload(self):
        await self._server.unload()


class LocalPolisher:
    def __init__(self, model):
        self._model = model
        self._start = asyncio.create_task(model.start())

    async def polish(self, raw, app):
        await self._start
        # With "lists" the model still keeps anything that isn't clearly a list as
        # sentences. In a terminal, a pasted line break could run a command.
        asked = re.search(r"\bbullet points?\b", raw, re.I)
        structure = "prose" if "terminal" in app.lower() and not asked else "lists"
        result = ""
        for chunk in split(raw):
            text = await self._model.clean(chunk, structure)
            # Losing most of a passage is a mistake, unless it was only "um"s.
            if len(chunk.split()) > 6 and len(text) < len(chunk) / 5:
                raise PolishError("The local model's reply looked wrong")
            if len(text) > len(chunk) * 2 + 40:
                raise PolishError("The local model's reply looked wrong")
            if result and text:  # keep the text around a list off its lines
                result += "\n" if "\n" in result + text else " "
            result += text
        return result

    async def close(self):
        await asyncio.gather(self._start, return_exceptions=True)
