# voicely

An open source alternative to Wispr Flow for Linux, made for Ubuntu and GNOME.

Hold a key, speak, let go. Clean text appears wherever your cursor is.

![Voicely listening](docs/listening.png)

- **Your voice stays on your computer.** Whisper large-v3-turbo turns speech into text locally, on your GPU or CPU.
- **Claude cleans up the text.** It fixes punctuation, drops the "um"s and applies your corrections, so "at five, no wait, six" becomes "at 6". This step is optional.
- **Works in most apps**, terminals included, and puts your clipboard back afterwards.
- **Fails safely.** If the GPU is unavailable, the CPU takes over. If Claude can't be reached, you get the text as Whisper heard it.

## Requirements

- GNOME 48 to 50 on Wayland. Tested on Ubuntu 26.04 with GNOME 50.
- About 5 GB of disk space, or 3 GB without an NVIDIA GPU.
- Optional: an NVIDIA GPU with at least 2 GB of free memory.

## Quick start

```bash
sudo apt install git pulseaudio-utils libglib2.0-bin
```

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

```bash
git clone https://github.com/Anasnew99/voicely.git
```

```bash
./voicely/install.sh
```

Log out and back in, click into any text box, hold **Super+Z** and speak.

To turn on the cleanup, add a [Claude API key](https://platform.claude.com/):

```bash
voicely key
```

The [setup guide](docs/setup.md) covers each step in detail, plus microphones, languages, shortcuts and fixes for common problems.

## Using it

| Keys | What happens |
|---|---|
| Hold **Super+Z**, speak, let go | Types what you said |
| Tap **Super+Z**, speak, tap again | The same, hands-free |
| Click the **microphone button** beside the cursor, speak, click again | The same, with the mouse |
| **Esc** while it is listening or working | Discards the dictation |

The microphone button appears when you click into a text field, and hides while you type. Password fields and terminals don't get one. You can [turn it off](docs/setup.md#7-turn-the-microphone-button-off).

![The microphone button beside the text cursor](docs/mic-button.png)

| Command | What it does |
|---|---|
| `voicely status` | Shows the engines and microphone in use |
| `voicely config` | Opens the settings |
| `voicely key` | Saves a Claude API key |
| `voicely file talk.mp3` | Transcribes an audio file (needs `ffmpeg`) |

## Speed

Measured on a laptop with a GTX 1650 (4 GB) and an i5-11400H, before cleanup:

| Speech | GPU | CPU |
|---|---|---|
| 7 seconds | 1.2 s | 4 s |
| 22 seconds | 1.4 s | 4.4 s |

Whisper uses about 1 GB of GPU memory while loaded and gives it back after 10 idle minutes.

## Privacy

- The microphone is only open while you dictate. Audio is never saved or sent anywhere.
- With cleanup on, Claude receives the transcript, the name of the app you are typing in, and your vocabulary and style settings. Set `polish = "off"` to keep everything on your computer.
- The microphone button uses what apps already tell GNOME: that a text field is focused, its type, and where the cursor is. It doesn't read your text.
- Logs hold timings and errors, not what you said.
- To paste, Voicely puts the text on your clipboard for a moment. A clipboard history extension may keep a copy.

## Contributing

Issues and pull requests are welcome. [CLAUDE.md](CLAUDE.md) explains how the code fits together and how to run the tests, for people as well as for Claude Code.

## License

[MIT](LICENSE). Voicely is not affiliated with Anthropic, OpenAI or Wispr.
