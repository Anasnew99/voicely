# Setup guide

1. [Check your system](#1-check-your-system)
2. [Install](#2-install)
3. [Choose your microphone](#3-choose-your-microphone)
4. [Choose how text is cleaned up](#4-choose-how-text-is-cleaned-up)
5. [Settings](#5-settings)
6. [Change the shortcut](#6-change-the-shortcut)
7. [Turn the microphone button off](#7-turn-the-microphone-button-off)
8. [Fix problems](#8-fix-problems)
9. [Update or uninstall](#9-update-or-uninstall)

## 1. Check your system

You need GNOME 48, 49 or 50 on Wayland:

```bash
gnome-shell --version; echo $XDG_SESSION_TYPE
```

If you have an NVIDIA GPU, check that its driver works. This should list your card:

```bash
nvidia-smi
```

You don't need to install CUDA. Without an NVIDIA GPU, Voicely uses the CPU.

## 2. Install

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

This downloads the 1.6 GB Whisper model and, if you have an NVIDIA GPU, about 1.4 GB of packages. It installs for your user only and doesn't need `sudo`.

**Log out and back in.** GNOME only finds new extensions at login. Then click into any text box, hold **Super+Z**, say a sentence and let go. The first dictation takes a few seconds longer while Whisper loads.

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

## 4. Choose how text is cleaned up

The installer asks this the first time. You can change your mind at any time.

### On your computer (default)

[S1-mini](https://huggingface.co/superwhisper/s1-mini) by Superwhisper cleans up the text on your processor. It is private, works offline and only knows English. If you dictate in another language, you get the text as Whisper heard it.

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

4. Add your languages to `languages` with `voicely config`, for example `["en", "hi"]`.

### With Claude Code

This is off unless you turn it on. Voicely then runs your own copy of [Claude Code](https://code.claude.com/docs) for each dictation, which counts toward your plan's usage limits. In our tests, cleaning up a sentence took between 1 and 3 seconds.

Anthropic's [terms on sign-in and credentials](https://code.claude.com/docs/en/legal-and-compliance) apply. They direct apps made for other people to API keys, so read them before choosing this.

1. Sign in to Claude Code:

```bash
claude auth login
```

2. Run `voicely config` and set `polish = "claude-code"`.

### Check it

The "Polishing" line shows which one is in use:

```bash
voicely status
```

## 5. Settings

```bash
voicely config
```

This opens `~/.config/voicely/config.toml`. Changes apply to your next dictation.

| Setting | Default | What it does |
|---|---|---|
| `languages` | `["en"]` | Languages you speak, such as `["en", "hi"]`. With several, Voicely picks the closest match each time. `[]` allows any. |
| `vocabulary` | `[]` | Names and terms to spell correctly |
| `microphone` | `""` | A name from `pactl list short sources`. Empty means the system default. |
| `device` | `"auto"` | `"auto"`, `"gpu"` or `"cpu"` |
| `idle_unload_minutes` | `10` | When to free the GPU and memory |
| `polish` | `"local"` | `"local"`, `"api"`, `"claude-code"` or `"off"` |
| `model` | `"claude-haiku-5-5"` | The Claude model, if you use Claude |
| `style` | `""` | Extra instructions for Claude, such as `"Use British spelling."` |
| `trailing_space` | `true` | Adds a space after the text |

## 6. Change the shortcut

The shortcut must include Super, Ctrl, Alt or Shift for hold-to-talk to work. For example, to use Super+X:

```bash
gsettings --schemadir ~/.local/share/gnome-shell/extensions/voicely@anasnew99.github.io/schemas set org.gnome.shell.extensions.voicely dictate "['<Super>x']"
```

## 7. Turn the microphone button off

A small microphone button appears just above the cursor when you click into a text field. To hide it for good:

```bash
gsettings --schemadir ~/.local/share/gnome-shell/extensions/voicely@anasnew99.github.io/schemas set org.gnome.shell.extensions.voicely mic-button false
```

Use `true` to bring it back. Both take effect at once.

## 8. Fix problems

| Problem | What to try |
|---|---|
| Nothing happens on Super+Z | Log out and back in. Then run `gnome-extensions info voicely@anasnew99.github.io`; it should say `ACTIVE`. If not, run `gnome-extensions enable voicely@anasnew99.github.io`. |
| No microphone button in an app | Some apps don't tell GNOME where their cursor is. Super+Z still works there. Password fields and terminals never get the button. |
| "No sound from the microphone" | The microphone is muted or the wrong one is selected. See [step 3](#3-choose-your-microphone). |
| "Didn't catch any words" | Speak closer to the microphone and check its input level. |
| "Typed without polish" | The message says why, such as a rejected key or no connection. If the local model is missing, run `./install.sh --polish local`. |
| Always slow | Run `voicely status` just after dictating. If the speech model is on `cpu`, the GPU is full or its driver isn't working. |
| Wrong words or language | Add names to `vocabulary`, and list only the languages you speak in `languages`. |
| "Copied. Paste it with Ctrl+V" | No window had focus, so the text is on your clipboard. |

For more detail, read the log:

```bash
journalctl --user -u voicely -e
```

## 9. Update or uninstall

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
