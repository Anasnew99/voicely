# Voicely

Hold-to-talk dictation for GNOME on Wayland. Whisper runs locally; Claude optionally cleans up the transcript.

## How it fits together

- `extension/extension.js` runs inside GNOME Shell: shortcut, on-screen pill, clipboard and paste. Wayland lets nothing else do these without root or permission prompts.
- `extension/micButton.js` is the microphone button beside the text cursor. It listens to GNOME's input method and IBus signals, the same ones the on-screen keyboard uses.
- `voicely/service.py` is the background service. The extension calls it over D-Bus (`io.github.anasnew99.Voicely`): `Start`, `Stop`, `Cancel`. It answers with the signals `State`, `Level` and `Result`.
- `voicely/recorder.py` records with `parecord`, only between start and stop.
- `voicely/speech.py` owns `voicely/worker.py`, a separate process that holds Whisper. Killing it is how GPU memory is freed and how GPU crashes are survived.
- `voicely/polish.py` calls Claude, through the API or the user's own `claude`.
- `voicely/config.py` holds the settings, their defaults and the shipped `config.toml` text.

`install.sh` copies everything to `~/.local/share`. Running code is the installed copy, not this folder.

## Commands

Both test commands need an installed Voicely for its Python packages and model.

```bash
# Unit tests, about 6 s. No GPU, network or microphone.
PYTHONPATH=. ~/.local/share/voicely/venv/bin/python -m unittest discover tests

# Full flow in an invisible GNOME session, about 60 s. Needs a short WAV of clear English speech.
tests/e2e.sh speech.wav

# Use your changes. Python changes apply at once; extension changes need a log out.
./install.sh

journalctl --user -u voicely -f
```

## Rules

- Never lose a dictation. If Claude fails, type the raw transcript and say why. If the GPU fails, retry the same audio on the CPU.
- Never use Claude Code unless the settings say `polish = "claude-code"`. It spends the user's own plan, so don't make it a fallback.
- Never log or save what the user said, and never save audio.
- Never listen when the user can't tell: the pill shows whenever the microphone is open, and `disable()` (which runs at screen lock) cancels.
- Messages in the pill are for users: short, plain, no stack traces.
- Keep the model ID, defaults and settings in sync across `config.py`, `README.md` and `docs/setup.md`. A unit test checks `config.toml` against the defaults.

## Easy to get wrong

- **Extension changes need a new login.** GNOME Shell on Wayland can't reload an extension's code. Use `tests/e2e.sh` instead of logging out each time.
- **GNOME Shell drops API between versions.** `shell-version` in `metadata.json` lists what is supported; only 50 has been tested.
- **Focus events come in bursts, in no fixed order.** An app may send the cursor position before `focus-in`, send `focus-out` twice, or send empty or `NaN` positions. `micButton.js` waits for them to settle.
- **The microphone button must not take focus** or cover anything but the text field, so it sits on the cursor's own line.
- **Copy clipboard bytes inside the `get_content` callback.** The shell frees them afterwards.
- **Always drain the recorder's pipe.** Otherwise `Process.wait()` never returns.
- **NVIDIA libraries come from pip**, so `speech.py` sets `LD_LIBRARY_PATH` before starting the worker. It can't be set from inside the process.
- **Whisper on the GPU uses `int8_float32`.** GTX 16-series cards have trouble with float16.
- **Thinking is turned off only for Haiku models.** Other current Claude models reject `thinking: disabled`.
- **`claude_binary()` checks `~/.local/bin` itself**, because a systemd service often has a shorter `PATH`.
