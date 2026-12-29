# Voicely

Hold-to-talk dictation for GNOME on Wayland. Speech becomes text locally, with Cohere Transcribe 2 Nano (recommended) or Whisper. S1-mini, also local, cleans up the transcript by default; Claude is the choice for languages other than English.

## How it fits together

- `extension/extension.js` runs inside GNOME Shell: shortcut, on-screen pill, clipboard and paste. Wayland lets nothing else do these without root or permission prompts.
- `extension/cursorButtons.js` holds the microphone and rewrite buttons just above the text cursor. It listens to GNOME's input method and IBus signals, the same ones the on-screen keyboard uses.
- `voicely/service.py` is the background service. The extension calls it over D-Bus (`io.github.anasnew99.Voicely`): `Start`, `Stop`, `Cancel`, `Offers`, `Rewrite`. It answers with the signals `State`, `Level`, `Result` and `Rewritten`.
- `voicely/recorder.py` records with `parecord`, only between start and stop.
- `voicely/speech.py` picks the speech engine, and turns to the other one if it fails. It also owns `voicely/worker.py`, a separate process that holds Whisper. Killing it is how GPU memory is freed and how GPU crashes are survived.
- `voicely/nano.py` is the Cohere Transcribe 2 Nano engine: it finds the speech, cuts it into pieces and sends them to the model.
- `voicely/llama.py` runs one model in a llama.cpp process, on the CPU, over a private socket. Nano, S1-mini and Gemma each have their own.
- `voicely/polish.py` picks the cleanup backend and calls Claude, through the API or the user's own `claude`.
- `voicely/local.py` cleans up text with S1-mini.
- `voicely/rewrite.py` rewrites text when the user clicks the rewrite button, with Gemma 4 E2B or Claude. Off by default.
- `voicely/config.py` holds the settings, their defaults and the shipped `config.toml` text.

`install.sh` asks about speech, then cleanup (unless speech is off), then rewriting, and only about settings that `config.toml` doesn't have yet. It copies everything to `~/.local/share`. Running code is the installed copy, not this folder.

## Commands

Both test commands need an installed Voicely for its Python packages and model.

```bash
# Unit tests, about 25 s. No GPU, network or microphone.
PYTHONPATH=. ~/.local/share/voicely/venv/bin/python -m unittest discover tests

# The installer's questions, in a throwaway home folder; also part of the above.
PYTHONPATH=. ~/.local/share/voicely/venv/bin/python -m unittest tests/test_install.py

# Full flow in an invisible GNOME session, about 80 s. Needs a short WAV of clear English speech.
# Uses Nano if it is installed; put SPEECH=whisper in front to test Whisper.
tests/e2e.sh speech.wav

# The same in two halves, which can run at the same time.
tests/e2e.sh speech.wav dictation
tests/e2e.sh speech.wav rewriting

# Use your changes. Python changes apply at once; extension changes need a log out.
./install.sh

journalctl --user -u voicely -f
```

## Rules

- Never lose a dictation. If cleanup fails, type the raw transcript and say why. If the GPU fails, retry the same audio on the CPU. If Nano fails, restart it and retry, then try Whisper if it is installed.
- Never rewrite unless the user clicks the button. Cleanup keeps their words; rewriting may not.
- Never paste a rewrite over anything but the text it was made from. If that is no longer selected, leave it on the clipboard.
- Use only the cleanup and rewriting backends the settings name. Never fall back from local to Claude: people choose local for privacy. Claude Code also spends the user's own plan.
- Always call the model "S1-mini" by "Superwhisper", spelled that way. Its license requires it, and requires LICENSE and NOTICE to stay beside the model file.
- Never log or save what the user said, and never save audio.
- Never listen when the user can't tell: the pill shows whenever the microphone is open, and `disable()` (which runs at screen lock) cancels.
- Messages in the pill are for users: short, plain, no stack traces.
- Keep the model ID, defaults and settings in sync across `config.py`, `README.md` and `docs/setup.md`. A unit test checks `config.toml` against the defaults.

## Easy to get wrong

- **Extension changes need a new login.** GNOME Shell on Wayland can't reload an extension's code. Use `tests/e2e.sh` instead of logging out each time.
- **GNOME Shell drops API between versions.** `shell-version` in `metadata.json` lists what is supported; only 50 has been tested.
- **Focus events come in bursts, in no fixed order.** An app may send the cursor position before `focus-in`, send `focus-out` twice, or send empty or `NaN` positions. `cursorButtons.js` waits for them to settle.
- **The buttons must not take focus** or cover the line being typed, so they sit just above it, or below when the window has no room above.
- **A dictation is rewritten by selecting it again** with Shift+Left, then checking the primary selection (what a middle click pastes) before anything is replaced.
- **Gemma gets worked examples only with English text.** They stop it from carrying out requests, but pull other languages into their own. Without `REMINDER` it translates to English. `translated()` refuses what slips through.
- **Pasting over a selection makes GTK announce a new one that isn't there**, so `cursorButtons.js` ignores selections for a second after Voicely pastes.
- **Enter and Esc are taken from the app for the whole dictation**, not only while listening. An early second Enter would send a chat message before the text is typed.
- **Copy clipboard bytes inside the `get_content` callback.** The shell frees them afterwards.
- **Always drain the recorder's pipe.** Otherwise `Process.wait()` never returns.
- **NVIDIA libraries come from pip**, so `speech.py` sets `LD_LIBRARY_PATH` before starting the worker. It can't be set from inside the process.
- **Nano makes up words for silence.** `nano.py` sends it only the parts where the voice detector finds speech.
- **Nano refuses audio longer than about 35 seconds**, so long dictations go in pieces of up to 30.
- **Nano's "clean" mode works only through chat completions**, as the system message `<|clean|><|en|>`. The transcription endpoint always keeps every "um".
- **Nano needs exactly one language.** It never says which one it heard. Other settings go to Whisper; `nano.supports()` decides, in the installer too.
- **Whisper on the GPU uses `int8_float32`.** GTX 16-series cards have trouble with float16.
- **Thinking is turned off only for Haiku models.** Other current Claude models reject `thinking: disabled`.
- **S1-mini needs its exact system prompt and control line**, with thinking turned off. Any other wording gives garbled or empty output. An empty reply is correct for "um, uh".
- **S1-mini gets `Structure: lists` everywhere except terminals**, where a pasted line break could run a command. It is careful: anything that isn't clearly a list stays as sentences. The extension sends "Terminal" as the app name for every terminal.
- **`claude_binary()` checks `~/.local/bin` itself**, because a systemd service often has a shorter `PATH`.
