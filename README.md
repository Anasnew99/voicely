# voicely

An open source alternative to Wispr Flow for Linux, made for Ubuntu and GNOME.

Hold a key, speak, let go. Clean text appears wherever your cursor is.

[![Voicely demo: dictating into a browser, a terminal and a note](docs/demo.gif)](docs/demo.mp4)

[Watch the demo in full quality](docs/demo.mp4) (66 seconds, no sound)

![Voicely listening](docs/listening.png)

- **Your voice stays on your computer.** Whisper large-v3-turbo turns speech into text locally, on your GPU or CPU.
- **Your text is cleaned up.** It drops the "um"s, fixes punctuation and applies your corrections, so "at five, no wait, six" becomes "at 6".
- **You choose where that happens.** By default, a small model does it on your computer, privately and offline. For languages other than English, choose Claude.
- **Works in most apps**, terminals included, and puts your clipboard back afterwards.
- **Fails safely.** If the GPU is unavailable, the CPU takes over. If the cleanup fails, you get the text as Whisper heard it.

## Requirements

- GNOME 48 to 50 on Wayland. Tested on Ubuntu 26.04 with GNOME 50.
- About 5.5 GB of disk space, or 3.5 GB without an NVIDIA GPU.
- About 1 GB of free memory for the cleanup model.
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

### On your computer, or with Claude?

The installer asks how to clean up your text:

| | On your computer (default) | With Claude |
|---|---|---|
| Model | [S1-mini](https://huggingface.co/superwhisper/s1-mini) by Superwhisper | Claude Haiku 5.5 |
| Privacy | Nothing leaves your computer | The text is sent to Anthropic, never the audio |
| Languages | English | Many |
| Works offline | Yes | No |
| Uses your vocabulary and style settings | No | Yes |
| Needs | 0.5 GB download | A [Claude API key](https://platform.claude.com/) |

On 29 messy English dictations, the two did about equally well. Claude was better with code terms such as "camelCase". To switch later:

```bash
./voicely/install.sh --polish api
```

The [setup guide](docs/setup.md) covers each step in detail, plus microphones, languages, shortcuts and fixes for common problems.

## Using it

| Keys | What happens |
|---|---|
| Hold **Super+Z**, speak, let go | Types what you said |
| Tap **Super+Z**, speak, press **Enter** or tap again | The same, hands-free |
| Click the **microphone button** above the cursor, speak, press **Enter** or click again | The same, with the mouse |
| **Esc** while it is listening or working | Discards the dictation |

While you dictate, Enter goes to Voicely and not to the app, so it won't send a message early.

The microphone button appears when you click into a text field, and hides while you type. Password fields and terminals don't get one. You can [turn it off](docs/setup.md#7-turn-the-microphone-button-off).

![The microphone button above the text cursor](docs/mic-button.png)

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

Cleanup on your computer then adds about 0.3 seconds for a sentence, or 2.6 seconds for a long paragraph. It runs on the CPU, so the GPU stays free for Whisper.

Whisper uses about 1 GB of GPU memory while loaded, and S1-mini about 1 GB of normal memory. Both are freed after 10 idle minutes.

## Privacy

- The microphone is only open while you dictate. Audio is never saved or sent anywhere.
- With the default cleanup, nothing leaves your computer.
- If you choose Claude, it receives the transcript, the name of the app you are typing in, and your vocabulary and style settings.
- The microphone button uses what apps already tell GNOME: that a text field is focused, its type, and where the cursor is. It doesn't read your text.
- Logs hold timings and errors, not what you said.
- To paste, Voicely puts the text on your clipboard for a moment. A clipboard history extension may keep a copy.

## Contributing

Issues and pull requests are welcome. [CLAUDE.md](CLAUDE.md) explains how the code fits together and how to run the tests, for people as well as for Claude Code.

## License

[MIT](LICENSE). The installer downloads these separately, under their own licenses:

- [S1-mini](https://huggingface.co/superwhisper/s1-mini) by Superwhisper: Apache 2.0 with a naming clause. Any app that uses it must keep that name.
- [llama.cpp](https://github.com/ggml-org/llama.cpp), which runs S1-mini: MIT.
- [Whisper large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo): MIT.

Voicely is not affiliated with Anthropic, OpenAI, Superwhisper or Wispr.
