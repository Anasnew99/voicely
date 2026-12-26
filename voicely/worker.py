"""Speech-to-text process: loads Whisper once, then answers requests on stdin.

It is a separate process so that ending it hands all GPU memory back, and so a
GPU failure cannot take the service down.

Request:  one JSON line {"bytes": n, "languages": [...], "vocabulary": [...]},
          then n bytes of 16 kHz mono s16le audio.
Response: one JSON line {"text": ..., "language": ...} or {"error": ...}.
"""
import json
import os
import sys


def main():
    model_dir, device = sys.argv[1:3]
    # Libraries may print; keep the real stdout for replies only.
    out = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)

    def reply(**message):
        out.write(json.dumps(message) + "\n")

    try:
        import numpy as np
        from faster_whisper import WhisperModel

        if device == "cuda":
            model = WhisperModel(model_dir, device="cuda", compute_type="int8_float32")
        else:
            model = WhisperModel(
                model_dir, device="cpu", compute_type="int8",
                cpu_threads=min(6, os.cpu_count() or 4),
            )
        # The first run compiles kernels; do it now, while the user is talking.
        list(model.transcribe(np.zeros(16000, np.float32), language="en", beam_size=1)[0])
    except Exception as e:
        reply(error=f"{type(e).__name__}: {e}")
        return 1
    reply(ready=True)

    stdin = sys.stdin.buffer
    while line := stdin.readline():
        try:
            request = json.loads(line)
            pcm = stdin.read(request["bytes"])
            audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
            languages = request["languages"]
            language = languages[0] if len(languages) == 1 else None
            if len(languages) > 1:
                _, _, ranked = model.detect_language(audio, vad_filter=True)
                language = next((l for l, _ in ranked if l in languages), languages[0])
            segments, info = model.transcribe(
                audio,
                language=language,
                beam_size=5 if device == "cuda" else 1,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                condition_on_previous_text=False,
                hotwords=", ".join(request["vocabulary"]) or None,
            )
            reply(text="".join(s.text for s in segments).strip(), language=info.language)
        except Exception as e:
            reply(error=f"{type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
