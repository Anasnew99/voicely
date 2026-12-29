"""Settings, read from ~/.config/voicely/config.toml each time a dictation starts."""
import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "voicely"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "voicely"
CONFIG_FILE = CONFIG_DIR / "config.toml"
KEY_FILE = CONFIG_DIR / "api_key"

DEFAULT_TOML = '''\
# Voicely settings. Changes apply to your next dictation.

# What turns speech into text, on this computer:
#   "cohere-nano"  Cohere Transcribe 2 Nano. Fast, even without a graphics card.
#                  One language at a time: ar, de, el, en, es, fr, it, ja, ko,
#                  nl, pl, pt, vi or zh. Can't use the vocabulary below.
#   "whisper"      Whisper large-v3-turbo. Slower, but knows about 99 languages,
#                  can tell them apart, and uses the vocabulary.
# If one fails or doesn't know your language, the other is used if installed.
# To install one: ./install.sh --speech whisper
speech = "cohere-nano"

# Languages you speak, as codes such as "en", "hi", "es".
# One language is fastest and most accurate. With several, Whisper picks the
# closest match each time. An empty list means any language.
languages = ["en"]

# Names and terms to spell correctly, e.g. ["GNOME", "Kubernetes", "Priya"].
# Used by Whisper and Claude.
vocabulary = []

# Microphone name from `pactl list short sources`. Empty uses the system default.
microphone = ""

# Where Whisper runs: "auto" (GPU, or CPU if the GPU is full), "gpu" or "cpu".
# Cohere Transcribe 2 Nano always runs on the CPU.
device = "auto"

# Free the memory after this many idle minutes.
idle_unload_minutes = 10

# What cleans up the text:
#   "local"        S1-mini by Superwhisper, on this computer. English only.
#   "api"          Claude, with your API key; save one with `voicely key`
#   "claude-code"  Claude, with your own Claude Code sign-in; counts toward your
#                  plan's limits
#   "off"          nothing; you get the text as it was heard
# With "local" or "off", nothing leaves this computer.
polish = "local"

# These two apply to Claude only.
model = "claude-haiku-5-5"
# Extra instructions, e.g. "Use British spelling."
style = ""

# Add a space after the text, so dictations run on from each other.
trailing_space = true
'''


@dataclass
class Config:
    speech: str = "cohere-nano"
    languages: list = field(default_factory=lambda: ["en"])
    vocabulary: list = field(default_factory=list)
    microphone: str = ""
    device: str = "auto"
    idle_unload_minutes: float = 10
    polish: str = "local"
    model: str = "claude-haiku-5-5"
    style: str = ""
    trailing_space: bool = True


CHOICES = {
    "speech": ("cohere-nano", "whisper"),
    "device": ("auto", "gpu", "cpu"),
    "polish": ("local", "api", "claude-code", "off"),
}


def load(path=CONFIG_FILE):
    """Return (config, problem). A bad file gives defaults plus a message."""
    try:
        raw = tomllib.loads(path.read_text())
    except FileNotFoundError:
        return Config(), None
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        return Config(), f"config.toml: {e}"

    config, problem = Config(), None
    for f in fields(Config):
        if f.name not in raw:
            continue
        value, default = raw[f.name], getattr(config, f.name)
        number = isinstance(default, (int, float)) and not isinstance(default, bool)
        ok = (
            isinstance(value, (int, float)) and not isinstance(value, bool)
            if number else type(value) is type(default)
        )
        if ok and isinstance(value, list):
            ok = all(isinstance(v, str) for v in value)
        if ok and f.name in CHOICES:
            ok = value in CHOICES[f.name]
        if ok:
            setattr(config, f.name, value)
        else:
            problem = f"config.toml: '{f.name}' has an invalid value, using the default"
    return config, problem
