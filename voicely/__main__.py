"""The `voicely` command."""
import argparse
import asyncio
import getpass
import json
import os
import subprocess
import sys

from . import config as settings


def cmd_service(_):
    from .service import main
    main()


def cmd_key(_):
    """Save a Claude API key where only this user can read it."""
    key = getpass.getpass("Claude API key (hidden as you paste): ").strip()
    if not key:
        sys.exit("Nothing entered; no change made.")
    settings.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(settings.KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(key + "\n")
    print(f"Saved to {settings.KEY_FILE}")


def cmd_config(_):
    ensure_config()
    subprocess.run(["xdg-open", str(settings.CONFIG_FILE)], check=False)


def ensure_config():
    if not settings.CONFIG_FILE.exists():
        settings.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        settings.CONFIG_FILE.write_text(settings.DEFAULT_TOML)


async def _status():
    from dbus_fast import BusType, Message, MessageType
    from dbus_fast.aio import MessageBus
    from .service import BUS_NAME, PATH
    bus = await MessageBus(bus_type=BusType.SESSION).connect()
    reply = await bus.call(Message(destination=BUS_NAME, path=PATH,
                                   interface=BUS_NAME, member="Status"))
    bus.disconnect()
    if reply.message_type is MessageType.ERROR:
        sys.exit(f"Service isn't running: {reply.body[0] if reply.body else reply.error_name}")
    return json.loads(reply.body[0])


def cmd_status(_):
    s = asyncio.run(_status())
    how = {"local": "S1-mini by Superwhisper, on this computer",
           "api": f"Claude API, {s['model']}",
           "claude-code": f"Claude Code sign-in, {s['model']}",
           "off": "off"}[s["polish"]]
    if s["polish_off_because"]:
        how += f" ({s['polish_off_because']})"
    rewriting = {"local": "Gemma 4 E2B, on this computer",
                 "api": f"Claude API, {s['model']}",
                 "claude-code": f"Claude Code sign-in, {s['model']}",
                 "off": "off"}[s["rewrite"]]
    if s["rewrite_problem"]:
        rewriting += f" ({s['rewrite_problem']})"
    print("Service:       running")
    print(f"Speech model:  {s['speech_model']}")
    if s["speech_model"] != "off":
        print(f"Polishing:     {how}")
    print(f"Rewriting:     {rewriting}")
    mic = subprocess.run(["pactl", "get-default-source"], capture_output=True, text=True)
    print(f"Microphone:    {settings.load()[0].microphone or mic.stdout.strip()}")
    if s["config_problem"]:
        print(f"Problem:       {s['config_problem']}")


def cmd_file(args):
    """Transcribe an audio file through the same pipeline."""
    from .local import LocalModel
    from .polish import PolishError, choose_backend, make_polisher
    from .speech import Speech, SpeechError

    async def go():
        config, problem = settings.load()
        if problem:
            print(problem, file=sys.stderr)
        pcm = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", args.path, "-ac", "1", "-ar", "16000",
             "-f", "s16le", "-"], check=True, capture_output=True).stdout
        speech, local_model = Speech(), LocalModel()
        try:
            try:
                raw, language, _ = await speech.transcribe(pcm, config)
            except SpeechError as e:
                sys.exit(str(e))
            backend, _ = await choose_backend(config)
            if backend and raw and (backend != "local" or language == "en"):
                polisher = make_polisher(backend, config, local_model)
                try:
                    raw = await polisher.polish(raw, "")
                except PolishError as e:
                    print(f"Not polished: {e}", file=sys.stderr)
                finally:
                    await polisher.close()
            print(raw)
        finally:
            await speech.unload()
            await local_model.unload()

    asyncio.run(go())


def main():
    parser = argparse.ArgumentParser(prog="voicely", description="Hold-to-talk dictation.")
    sub = parser.add_subparsers(required=True, metavar="command")
    for name, run, text in [
        ("status", cmd_status, "show what is running and which engines are used"),
        ("key", cmd_key, "save a Claude API key"),
        ("config", cmd_config, "open the settings file"),
        ("file", cmd_file, "transcribe an audio file"),
        ("service", cmd_service, "run the background service"),
    ]:
        p = sub.add_parser(name, help=text)
        p.set_defaults(run=run)
        if name == "file":
            p.add_argument("path")
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
