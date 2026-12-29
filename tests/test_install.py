"""Runs install.sh in a throwaway home folder, with stand-ins for everything
that downloads, or that would touch this computer."""
import os
import platform
import pty
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).parent.parent

# Stands in for the virtual environment's Python.
PYTHON = f"""#!{sys.executable}
import os, sys
args = sys.argv[1:]
if "snapshot_download" in " ".join(args):
    repo, folder = args[2], args[-1]
    os.makedirs(folder)
    if "whisper" in repo:
        open(folder + "/model.bin", "w").close()
    print("DOWNLOAD", repo.split("/")[1])
elif args[-1:] == ["status"]:
    print("STATUS")
else:
    os.execv({sys.executable!r}, [{sys.executable!r}, *args])
"""
UV = """#!/bin/sh
for last; do :; done
[ "$last" != - ] || cat > /dev/null
[ "$1" != venv ] || { mkdir -p "$last/bin"; cp "$STUBS/venv-python" "$last/bin/python"; }
"""
CURL = "#!/bin/sh\necho DOWNLOAD llama.cpp\n"
GSETTINGS = "#!/bin/sh\n[ \"$1\" != get ] || echo '@as []'\n"
QUIET = "#!/bin/sh\n"
NANO, S1, GEMMA, LLAMA = ("cohere-transcribe-2.0-nano-GGUF", "s1-mini-GGUF",
                          "gemma-4-E2B-it-GGUF", "llama.cpp")
WHISPER = "faster-whisper-large-v3-turbo"


@unittest.skipUnless(platform.machine() == "x86_64", "the questions depend on the processor")
class InstallTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.stubs = Path(folder.name) / "home", Path(folder.name) / "stubs"
        self.home.mkdir()
        self.stubs.mkdir()
        for name, script in {
                "venv-python": PYTHON, "uv": UV, "curl": CURL, "gsettings": GSETTINGS,
                **dict.fromkeys(("tar", "sha256sum", "parecord", "glib-compile-schemas", "gnome-shell",
                                 "systemctl", "busctl", "nvidia-smi"), QUIET)}.items():
            (self.stubs / name).write_text(script)
            (self.stubs / name).chmod(0o755)
        # The stand-in for curl leaves no archive to delete.
        (self.stubs / "rm").write_text('#!/bin/sh\nexec /bin/rm -f "$@"\n')
        (self.stubs / "rm").chmod(0o755)
        self.config = self.home / ".config/voicely/config.toml"

    def install(self, *arguments, answers=None, fails=False):
        """Returns (questions asked, things downloaded, all output)."""
        env = {"HOME": str(self.home), "PATH": f"{self.stubs}:/usr/bin:/bin", "STUBS": str(self.stubs)}
        command = ["bash", str(REPO / "install.sh"), *arguments]
        if answers is None:
            stdin = subprocess.DEVNULL
        else:
            ours, stdin = pty.openpty()
            self.addCleanup(os.close, ours)
            self.addCleanup(os.close, stdin)
            os.write(ours, "".join(a + "\n" for a in answers).encode())
        done = subprocess.run(command, env=env, stdin=stdin, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, timeout=10)
        self.assertEqual(done.returncode != 0, fails, done.stdout)
        return (re.findall(r"^(SPEECH|CLEANUP|REWRITING):", done.stdout, re.M),
                set(re.findall(r"^DOWNLOAD (.*)", done.stdout, re.M)), done.stdout)

    def settings(self):
        text = self.config.read_text()
        return tuple(re.search(rf'^{name} = "(.*)"', text, re.M)[1] for name in ("speech", "polish", "rewrite"))

    def test_enter_gives_the_recommended_setup(self):
        asked, downloads, _ = self.install(answers=["", "", ""])
        self.assertEqual(asked, ["SPEECH", "CLEANUP", "REWRITING"])
        self.assertEqual(downloads, {NANO, S1, LLAMA})
        self.assertEqual(self.settings(), ("cohere-nano", "local", "off"))

    def test_no_speech_skips_cleanup(self):
        asked, downloads, output = self.install(answers=["3", ""])
        self.assertEqual(asked, ["SPEECH", "REWRITING"])
        self.assertEqual(downloads, {GEMMA, LLAMA})
        self.assertEqual((self.settings()[0], self.settings()[2]), ("off", "local"))
        self.assertIn("click the pencil", output)

    def test_other_choices(self):
        _, downloads, _ = self.install(answers=["2", "4", "1"])
        self.assertEqual(downloads, {WHISPER, GEMMA, LLAMA})
        self.assertEqual(self.settings(), ("whisper", "off", "local"))

    def test_claude_choices(self):
        for answer, setting in (("2", "api"), ("3", "claude-code")):
            self.install("--ask", answers=["", answer, ""])
            self.assertEqual(self.settings()[1], setting)

    def test_nonsense_is_asked_again(self):
        self.install(answers=["9", "x", "2", "0", "1", ""])
        self.assertEqual(self.settings(), ("whisper", "local", "off"))

    def test_nothing_chosen_installs_nothing(self):
        _, downloads, output = self.install(answers=["3", "2"], fails=True)
        self.assertIn("nothing to install", output)
        self.assertEqual((downloads, list(self.home.iterdir())), (set(), []))

    def test_asks_only_once(self):
        self.install(answers=["3", "1"])
        asked, downloads, _ = self.install(answers=[])
        self.assertEqual((asked, downloads - {LLAMA}), ([], set()))

    def test_asks_older_setups_only_what_is_new(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text('speech = "whisper"\npolish = "off"\n')
        self.assertEqual(self.install(answers=[""])[0], ["REWRITING"])
        self.assertEqual(self.settings(), ("whisper", "off", "off"))

    def test_asking_again_keeps_the_choices_on_enter(self):
        self.config.parent.mkdir(parents=True)
        for chosen in (("whisper", "claude-code", "api"), ("cohere-nano", "off", "local")):
            self.config.write_text('speech = "%s"\npolish = "%s"\nrewrite = "%s"\n' % chosen)
            asked, _, _ = self.install("--ask", answers=["", "", ""])
            self.assertEqual((len(asked), self.settings()), (3, chosen))

    def test_options_and_no_terminal(self):
        asked, downloads, _ = self.install("--speech", "off", "--rewrite", "local")
        self.assertEqual((asked, downloads), ([], {GEMMA, LLAMA}))
        _, downloads, _ = self.install("--speech", "cohere-nano")
        self.assertEqual(downloads - {LLAMA}, {NANO, S1})
        self.assertEqual(self.settings(), ("cohere-nano", "local", "local"))
        self.install("--speech", "nano", fails=True)


if __name__ == "__main__":
    unittest.main()
