# Setup guide

1. [Check your system](#1-check-your-system)
2. [Install](#2-install)
3. [Choose your microphone](#3-choose-your-microphone)
4. [Choose the speech model](#4-choose-the-speech-model)
5. [Choose how text is cleaned up](#5-choose-how-text-is-cleaned-up)
6. [Settings](#6-settings)
7. [Change the shortcut](#7-change-the-shortcut)
8. [Turn the microphone button off](#8-turn-the-microphone-button-off)
9. [Fix problems](#9-fix-problems)
10. [Update or uninstall](#10-update-or-uninstall)

## 1. Check your system

You need GNOME 48, 49 or 50 on Wayland:

```bash
gnome-shell --version; echo $XDG_SESSION_TYPE
```

If you plan to use Whisper with an NVIDIA GPU, check that its driver works. This should list your card:

```bash
nvidia-smi
```

You don't need to install CUDA. Without an NVIDIA GPU, everything runs on the CPU.

## 2. Install

Prefer to watch first? [This video](install.mp4) shows every step in 60 seconds.

Install the system packages. On distributions other than Ubuntu and Debian, look for the packages that provide `parecord` and `glib-compile-schemas`.

```bash
sudo apt install git pulseaudio-utils libglib2.0-bin
```

Install [uv](https://docs.astral.sh/uv/), which sets up Python for Voicely without touching your system's Python:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Open a new terminal, then:

```bash
git clone https://github.com/Anasnew99/voicely.git
```

```bash
./voicely/install.sh
```

The installer asks up to three questions; press Enter for the suggested answers. It then downloads about 1 GB of models, or more if you choose Whisper or rewriting. It installs for your user only and doesn't need `sudo`.

To change your answers later, run it with `--ask`. Pressing Enter then keeps what you have:

```bash
./voicely/install.sh --ask
```

**Log out and back in.** GNOME only finds new extensions at login. Then click into any text box, hold **Super+Z**, say a sentence and let go. With Whisper, the first dictation takes a few seconds longer while it loads.

## 3. Choose your microphone

Voicely uses the system default. See which one that is:

```bash
voicely status
```

A game controller, webcam or monitor can become the default without you noticing. Change it in **Settings → Sound → Input**.

To give Voicely its own microphone, list the names, then put one in the `microphone` setting:

```bash
pactl list short sources
```

## 4. Choose the speech model

The installer asks this the first time. Both models are private and work offline.

### Cohere Transcribe 2 Nano (recommended)

It is fast, even without a graphics card. It knows 14 languages: Arabic, Chinese, Dutch, English, French, German, Greek, Italian, Japanese, Korean, Polish, Portuguese, Spanish and Vietnamese.

It needs exactly one language in the `languages` setting, and it can't use `vocabulary`. To switch to it:

```bash
./voicely/install.sh --speech cohere-nano
```

### Whisper

Choose this for any other language, such as Hindi, if you switch between languages, or if you need `vocabulary`. It is slower, and works best with an NVIDIA GPU.

```bash
./voicely/install.sh --speech whisper
```

### None

Choose this if you only want to [rewrite](#rewriting) text you select. There is no dictation and no microphone button, and Super+Z only says that dictation is off.

```bash
./voicely/install.sh --speech off --rewrite local
```

### Check it

If both models are installed, the other one steps in when your choice fails or doesn't know your language. To see which one is in use, run `voicely status`.

## 5. Choose how text is cleaned up

The installer asks this the first time. You can change your mind at any time.

### On your computer (default)

[S1-mini](https://huggingface.co/superwhisper/s1-mini) by Superwhisper cleans up the text on your processor. It is private, works offline and only knows English. If you dictate in another language, you get the text as it was heard.

When you clearly list three or more things, it types them as a list, one per line. In a terminal it does this only if you say "bullet points", because a line break there can run a command.

It doesn't use the `vocabulary` and `style` settings, though Whisper still uses `vocabulary`.

To switch to it:

```bash
./voicely/install.sh --polish local
```

### With a Claude API key

Choose this for languages other than English. Your text is sent to Anthropic, but never your voice.

1. Switch to Claude:

```bash
./voicely/install.sh --polish api
```

2. Create a key in the [Claude Console](https://platform.claude.com/). Usage is billed to your Console account.
3. Save it. The key is hidden as you paste, and stored in `~/.config/voicely/api_key`, readable only by you.

```bash
voicely key
```

4. Set `languages` with `voicely config`, for example `["es"]`. For several, or for one that Nano doesn't know, [switch to Whisper](#whisper) too.

### With Claude Code

This is off unless you turn it on. Voicely then runs your own copy of [Claude Code](https://code.claude.com/docs) for each dictation, which counts toward your plan's usage limits. In our tests, cleaning up a sentence took between 1 and 3 seconds.

Anthropic's [terms on sign-in and credentials](https://code.claude.com/docs/en/legal-and-compliance) apply. They direct apps made for other people to API keys, so read them before choosing this.

1. Sign in to Claude Code:

```bash
claude auth login
```

2. Run `voicely config` and set `polish = "claude-code"`.

### Rewriting

Rewriting is separate from cleanup. It may change your wording to make the text clearer, so it only happens when you click the pencil button. That button appears after a dictation, and when you select text in a text field. Password fields and terminals never get it.

It is off until you choose what does it:

| Choice | What it uses |
|---|---|
| `local` | Gemma 4 E2B on your processor. Private and offline. A 2.8 GB download that needs about 3 GB of free memory while in use. |
| `api` | Claude, with [your API key](#with-a-claude-api-key) |
| `claude-code` | Claude, with [your Claude Code sign-in](#with-claude-code) |
| `off` | Nothing. The button is hidden. |

```bash
./voicely/install.sh --rewrite local
```

It uses the `style` and `vocabulary` settings, and takes up to 6,000 characters at a time. To undo a rewrite, press Ctrl+Z in the app.

Gemma works best in English. In other languages it sometimes changes a detail, such as "we" to "I", so read the result. It can also carry out a request instead of rewording it. If the reply comes back in another language, Voicely refuses it and leaves your text alone.

### Check it

The "Polishing" and "Rewriting" lines show what is in use:

```bash
voicely status
```

## 6. Settings

```bash
voicely config
```

This opens `~/.config/voicely/config.toml`. Changes apply to your next dictation.

| Setting | Default | What it does |
|---|---|---|
| `speech` | `"cohere-nano"` | `"cohere-nano"`, `"whisper"` or `"off"` |
| `languages` | `["en"]` | Languages you speak, such as `["en", "hi"]`. With several, Whisper picks the closest match each time. `[]` allows any. |
| `vocabulary` | `[]` | Names and terms to spell correctly. Used by Whisper, by Claude and for rewriting. |
| `microphone` | `""` | A name from `pactl list short sources`. Empty means the system default. |
| `device` | `"auto"` | Where Whisper runs: `"auto"`, `"gpu"` or `"cpu"` |
| `idle_unload_minutes` | `10` | When to free the GPU and memory |
| `polish` | `"local"` | `"local"`, `"api"`, `"claude-code"` or `"off"` |
| `rewrite` | `"off"` | What the pencil button uses: `"local"`, `"api"`, `"claude-code"` or `"off"` |
| `model` | `"claude-haiku-5-5"` | The Claude model, if you use Claude |
| `style` | `""` | Extra instructions for Claude and for rewriting, such as `"Use British spelling."` |
| `trailing_space` | `true` | Adds a space after the text |

## 7. Change the shortcut

The shortcut must include Super, Ctrl, Alt or Shift for hold-to-talk to work. For example, to use Super+X:

```bash
gsettings --schemadir ~/.local/share/gnome-shell/extensions/voicely@anasnew99.github.io/schemas set org.gnome.shell.extensions.voicely dictate "['<Super>x']"
```

## 8. Turn the microphone button off

A small microphone button appears just above the cursor when you click into a text field. To hide it for good:

```bash
gsettings --schemadir ~/.local/share/gnome-shell/extensions/voicely@anasnew99.github.io/schemas set org.gnome.shell.extensions.voicely mic-button false
```

Use `true` to bring it back. Both take effect at once.

## 9. Fix problems

| Problem | What to try |
|---|---|
| Nothing happens on Super+Z | Log out and back in. Then run `gnome-extensions info voicely@anasnew99.github.io`; it should say `ACTIVE`. If not, run `gnome-extensions enable voicely@anasnew99.github.io`. |
| No microphone button in an app | Some apps don't tell GNOME where their cursor is. Super+Z still works there. Password fields and terminals never get the button. |
| "No sound from the microphone" | The microphone is muted or the wrong one is selected. See [step 3](#3-choose-your-microphone). |
| "Dictation is off" | You chose no speech model. Run `./install.sh --speech cohere-nano`. |
| "Didn't catch any words" | Speak closer to the microphone and check its input level. |
| "Typed without polish" | The message says why, such as a rejected key or no connection. If the local model is missing, run `./install.sh --polish local`. |
| No pencil button | Rewriting is off until you [turn it on](#rewriting). In apps that don't report their cursor, it appears at the bottom of the screen after a dictation, but not for selected text. |
| "Select the text you want to rewrite" | Voicely couldn't find your last dictation in front of the cursor. Select the text, then click the pencil. |
| "The rewritten text was in another language" | Your text hasn't changed. Try again with a little more or less text selected, or use Claude for rewriting. |
| "Your languages need Whisper" | Run `./install.sh --speech whisper`, or list one language that Nano knows in `languages`. |
| Always slow | Run `voicely status` just after dictating. If it says Whisper is on the CPU, the GPU is full or its driver isn't working. Cohere Transcribe 2 Nano is faster there. |
| Wrong words or language | List only the languages you speak in `languages`. For names, switch to Whisper and add them to `vocabulary`. |
| "Copied. Paste it with Ctrl+V" | No window had focus, or the text you were rewriting was no longer selected. The new text is on your clipboard. |

For more detail, read the log:

```bash
journalctl --user -u voicely -e
```

## 10. Update or uninstall

To update, run these in the `voicely` folder, then log out and back in:

```bash
git pull
```

```bash
./install.sh
```

To remove everything except your settings and API key:

```bash
./uninstall.sh
```
