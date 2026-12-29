# voicely

**The free, private alternative to Wispr Flow and Grammarly for Ubuntu.**

Speak instead of typing, and rewrite clumsy text with a click, in almost any app. It all runs on your own computer: no account, no subscription, no weekly word limits, and nothing leaves your machine unless you choose Claude.

[![Voicely demo: dictating into a browser, a terminal and a note, making a list, and rewriting a sentence](docs/demo.gif)](docs/demo.mp4)

[Watch the demo in full quality](docs/demo.mp4) (88 seconds, no sound)

## What it does

| Dictate, like Wispr Flow | Rewrite, like Grammarly |
|---|---|
| ![Speaking three tasks, which appear as a numbered list](docs/lists.gif) | ![Selecting a sentence and clicking the pencil to rewrite it](docs/rewrite.gif) |
| Hold a key, speak, let go. Clean text appears at your cursor, and lists come out as lists. | Select text and click the pencil for a clearer version. You decide when; it never changes text by itself. |

- **Private by design.** Speech, cleanup and rewriting all run on your computer, even offline. Audio is never saved.
- **Free and open source.** MIT licensed. The models are free too.
- **Fast, even without a graphics card.** A 7-second sentence becomes text in about 0.3 seconds on a laptop processor.
- **Cleans up as you go.** It drops the "um"s, fixes punctuation and applies your corrections, so "at five, no wait, six" becomes "at 6".
- **Works in most apps**, terminals included, and puts your clipboard back afterwards.
- **Fails safely.** If the speech model fails, it restarts and tries again, and Whisper steps in if you have it. If the cleanup fails, you get the text as it was heard.
- **Your choice of models.** Use Whisper for about 99 languages, or Claude for cleanup and rewriting if you prefer it.

Voicely rewrites text when you ask. Unlike Grammarly, it doesn't underline mistakes as you type. Rewriting is optional: [choose it when you install](#3-rewriting).

## Requirements

- GNOME 48 to 50 on Wayland. Tested on Ubuntu 26.04 with GNOME 50.
- About 2 GB of disk space and 2 GB of free memory.
- An x86-64 processor (Intel or AMD). On others, Voicely uses Whisper, without cleanup on your computer.
- With Whisper: about 3.5 GB of disk space, or 5.5 GB with an NVIDIA GPU. The GPU is optional and needs 2 GB of free memory.
- With rewriting: about 3 GB more disk space, and 3 GB more memory while in use.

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

[![Installing Voicely: get the tools, clone the project, answer three questions, log out and back in, then dictate](docs/install.gif)](docs/install.mp4)

[Watch the installation in full quality](docs/install.mp4) (60 seconds, no sound). The downloads are sped up.

The installer asks up to three questions: what turns your speech into text, what cleans it up, and whether you want a rewrite button. To change your answers later, run `./voicely/install.sh --ask`.

### 1. Speech

Both models run on your computer:

| | Cohere Transcribe 2 Nano (recommended) | Whisper large-v3-turbo |
|---|---|---|
| Speed | Fast on any recent processor | Slower, and best with an NVIDIA GPU |
| Languages | 14, one at a time | About 99, and can tell them apart |
| Uses your vocabulary setting | No | Yes |
| Needs | 0.5 GB download | 1.6 GB download, plus 1.4 GB with an NVIDIA GPU |

Nano knows Arabic, Chinese, Dutch, English, French, German, Greek, Italian, Japanese, Korean, Polish, Portuguese, Spanish and Vietnamese. For other languages, such as Hindi, choose Whisper.

If you only want to rewrite text you select, choose **None**. There is then no dictation or microphone button, and the installer skips the cleanup question.

### 2. Cleanup

| | On your computer (default) | With Claude |
|---|---|---|
| Model | [S1-mini](https://huggingface.co/superwhisper/s1-mini) by Superwhisper | Claude Haiku 5.5 |
| Privacy | Nothing leaves your computer | The text is sent to Anthropic, never the audio |
| Languages | English | Many |
| Works offline | Yes | No |
| Uses your vocabulary and style settings | No | Yes |
| Needs | 0.5 GB download | A [Claude API key](https://platform.claude.com/) |

On 29 messy English dictations, the two did about equally well. Claude was better with code terms such as "camelCase". You can also use Claude with [your Claude Code sign-in](docs/setup.md#with-claude-code), or turn cleanup off.

### 3. Rewriting

Cleanup keeps your words. Rewriting makes the text clearer and more concise, and only happens when you click the pencil button. It is off unless you choose it.

It uses [Gemma 4 E2B](https://huggingface.co/google/gemma-4-E2B-it) on your computer. It is private and works offline, but it is a 2.8 GB download and needs about 3 GB of free memory while in use. A sentence takes about 2 seconds and a long paragraph about 8 on a laptop processor. It works best in English; read the result in other languages. To use Claude instead, which then gets the text you rewrite, run `./voicely/install.sh --rewrite api`.

The [setup guide](docs/setup.md) covers each step in detail, plus microphones, languages, shortcuts and fixes for common problems.

## Using it

| Keys | What happens |
|---|---|
| Hold **Super+Z**, speak, let go | Types what you said |
| Tap **Super+Z**, speak, press **Enter** or tap again | The same, hands-free |
| Click the **microphone button** above the cursor, speak, press **Enter** or click again | The same, with the mouse |
| Click the **pencil button** after a dictation | Rewrites what you just dictated, if [rewriting is on](#3-rewriting) |
| Select text in a text field, click the **pencil button** | Rewrites the selected text |
| **Esc** while it is listening or working | Discards the dictation, or stops the rewrite |

While you dictate, Enter goes to Voicely and not to the app, so it won't send a message early.

The microphone button appears when you click into a text field, and hides while you type. Password fields and terminals don't get one. You can [turn it off](docs/setup.md#8-turn-the-microphone-button-off).

![The microphone button above the text cursor](docs/mic-button.png)

| Command | What it does |
|---|---|
| `voicely status` | Shows the engines and microphone in use |
| `voicely config` | Opens the settings |
| `voicely key` | Saves a Claude API key |
| `voicely file talk.mp3` | Transcribes an audio file (needs `ffmpeg`) |

## Speed

Measured on a laptop with a GTX 1650 (4 GB) and an i5-11400H, before cleanup:

| Speech | Nano, CPU | Whisper, GPU | Whisper, CPU |
|---|---|---|---|
| 7 seconds | 0.3 s | 1.2 s | 4 s |
| 22 seconds | 1.6 s | 1.4 s | 4.4 s |

Cleanup on your computer then adds about 0.3 seconds for a sentence, or 2.6 seconds for a long paragraph. It runs on the CPU too.

While loaded, Nano uses about 0.8 GB of memory and S1-mini about 1 GB. Whisper uses about 1 GB of GPU memory. All of it is freed after 10 idle minutes.

## Privacy

- The microphone is only open while you dictate. Audio is never saved or sent anywhere.
- With the default cleanup, nothing leaves your computer.
- If you choose Claude for rewriting, it receives the text you click to rewrite, and the same details as below.
- If you choose Claude for cleanup, it receives the transcript, the name of the app you are typing in, and your vocabulary and style settings.
- The microphone button uses what apps already tell GNOME: that a text field is focused, its type, where the cursor is, and whether text is selected. The pencil button reads the selected text only when you click it.
- Logs hold timings and errors, not what you said.
- To paste, Voicely puts the text on your clipboard for a moment. A clipboard history extension may keep a copy.

## Contributing

Issues and pull requests are welcome. [CLAUDE.md](CLAUDE.md) explains how the code fits together and how to run the tests, for people as well as for Claude Code.

## License

[MIT](LICENSE). The installer downloads these separately, under their own licenses:

- [S1-mini](https://huggingface.co/superwhisper/s1-mini) by Superwhisper: Apache 2.0 with a naming clause. Any app that uses it must keep that name.
- [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano), in the [GGUF version by ggml-org](https://huggingface.co/ggml-org/cohere-transcribe-2.0-nano-GGUF): Apache 2.0.
- [Gemma 4 E2B](https://huggingface.co/google/gemma-4-E2B-it), if you choose it for rewriting, in the [GGUF version by ggml-org](https://huggingface.co/ggml-org/gemma-4-E2B-it-GGUF): Apache 2.0.
- [llama.cpp](https://github.com/ggml-org/llama.cpp), which runs them: MIT.
- [Whisper large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo), if you choose it: MIT.

Voicely is not affiliated with Anthropic, Cohere, Google, Grammarly, OpenAI, Superwhisper or Wispr.
