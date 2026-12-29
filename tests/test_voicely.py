"""Run: PYTHONPATH=. ~/.local/share/voicely/venv/bin/python -m unittest discover tests"""
import asyncio
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from voicely import config as settings, llama, local, nano, polish, recorder, rewrite, speech
from voicely.config import Config


class ConfigTest(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.toml"
            path.write_text(text)
            return settings.load(path)

    def test_shipped_file_matches_defaults(self):
        self.assertEqual(self.load(settings.DEFAULT_TOML), (Config(), None))

    def test_missing_file(self):
        self.assertEqual(settings.load(Path("/nonexistent")), (Config(), None))

    def test_bad_values_fall_back(self):
        for text in ('device = "tpu"', 'speech = "cohere"', 'languages = "en"', "languages = [1]",
                     "trailing_space = 1", "idle_unload_minutes = true"):
            config, problem = self.load(text)
            self.assertEqual(config, Config(), text)
            self.assertIn("invalid value", problem)

    def test_broken_file(self):
        config, problem = self.load("languages = [")
        self.assertEqual(config, Config())
        self.assertTrue(problem)


class AcceptTest(unittest.TestCase):
    def test_accept(self):
        self.assertEqual(polish.accept("um hello", " Hello. "), "Hello.")
        apology = "I'm sorry, but I can't help with that. Please send me the transcript."
        for bad in ("", "x" * 300, apology):
            with self.assertRaises(polish.PolishError):
                polish.accept("Um, uh.", bad)


class FakeClaude(BaseHTTPRequestHandler):
    status, body, seen = 200, {}, []

    def do_GET(self):
        self.send_error(404)

    def do_POST(self):
        self.seen.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        data = json.dumps(self.body).encode()
        self.send_response(self.status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


def reply(text, stop="end_turn"):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "m",
            "content": [{"type": "text", "text": text}], "stop_reason": stop,
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), FakeClaude)
        self.server.handle_error = lambda *_: None  # clients hang up early by design
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        FakeClaude.seen = []
        self.env = mock.patch.dict(os.environ, {
            "ANTHROPIC_API_KEY": "test",
            "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{self.server.server_port}"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.server.shutdown()
        self.server.server_close()

    def ask(self, status, body, model="claude-haiku-5-5"):
        FakeClaude.status, FakeClaude.body = status, body

        async def go():
            polisher = polish.ApiPolisher(Config(model=model, vocabulary=["Priya"]))
            try:
                return await polisher.polish("um hi priya", "Slack")
            finally:
                await polisher.close()
        return asyncio.run(go())

    def test_success(self):
        self.assertEqual(self.ask(200, reply("Hi Priya.")), "Hi Priya.")
        sent = FakeClaude.seen[0]
        self.assertEqual(sent["thinking"], {"type": "disabled"})
        self.assertIn("um hi priya", sent["messages"][0]["content"])
        self.assertIn("Slack", sent["messages"][0]["content"])

    def test_thinking_only_disabled_where_allowed(self):
        self.ask(200, reply("Hi."), "claude-sonnet-5-6")
        self.assertNotIn("thinking", FakeClaude.seen[0])

    def test_failures_become_messages(self):
        error = {"type": "error", "error": {"type": "x", "message": "credit balance is too low"}}
        for status, body, text in [
            (401, error, "rejected"), (400, error, "credits"), (404, error, "not found"),
            (200, reply("", "refusal"), "refusal"), (200, reply("Hi", "max_tokens"), "max_tokens"),
        ]:
            with self.assertRaisesRegex(polish.PolishError, text):
                self.ask(status, body)


class ChooseBackendTest(unittest.TestCase):
    def choose(self, setting, languages=("en",), ready=True):
        async def signed_in():
            return ready
        with (mock.patch.object(polish, "has_api_credentials", return_value=ready),
              mock.patch.object(polish, "claude_signed_in", signed_in),
              mock.patch.object(local, "installed", return_value=ready)):
            return asyncio.run(polish.choose_backend(
                Config(polish=setting, languages=list(languages))))

    def test_local_is_the_default(self):
        self.assertEqual(Config().polish, "local")

    def test_only_the_chosen_backend_is_used(self):
        for setting in ("local", "api", "claude-code"):
            self.assertEqual(self.choose(setting), (setting, ""))
            backend, reason = self.choose(setting, ready=False)
            self.assertIsNone(backend)
            self.assertTrue(reason)
        self.assertEqual(self.choose("off"), (None, ""))

    def test_local_needs_english(self):
        self.assertIsNone(self.choose("local", languages=["hi"])[0])
        self.assertEqual(self.choose("local", languages=["hi", "en"])[0], "local")
        self.assertEqual(self.choose("local", languages=[])[0], "local")


class LocalTest(unittest.TestCase):
    def test_split_keeps_every_word(self):
        for text in ("Hi.", "One. Two? Three! " * 200, "word " * 900, "a\n\nb. c"):
            chunks = local.split(text)
            self.assertEqual(" ".join(chunks).split(), text.split())
            self.assertLessEqual(max(map(len, chunks)), local.CHUNK)

    def polish(self, raw, *replies, app="Slack"):
        asked = []

        class Model:
            async def start(self):
                pass

            async def clean(self, text, structure):
                asked.append(structure)
                return replies[len(asked) - 1]

        async def go():
            return await local.LocalPolisher(Model()).polish(raw, app)
        return asyncio.run(go()), asked

    def test_polish(self):
        self.assertEqual(self.polish("Um, hi.", "Hi."), ("Hi.", ["lists"]))
        self.assertEqual(self.polish("Um, uh.", ""), ("", ["lists"]))

    def test_terminals_get_a_list_only_when_asked(self):
        self.assertEqual(self.polish("Hi.", "Hi.", app="Terminal")[1], ["prose"])
        self.assertEqual(self.polish("Buy bullet point milk", "- Milk", app="Terminal")[1], ["lists"])

    def test_long_text_keeps_lists_on_their_own_lines(self):
        raw = "word " * 299 + "end. " + "word " * 299 + "end."
        self.assertEqual(self.polish(raw, "a " * 400, "b " * 400)[0], "a " * 400 + " " + "b " * 400)
        text = "To do:\n" + "- a\n" * 200
        self.assertEqual(self.polish(raw, text, "b " * 400)[0], text + "\n" + "b " * 400)

    def test_bad_replies_are_refused(self):
        raw = "Please send the report to the whole team before Friday."
        for bad in ("", "Please.", "x" * 400):
            with self.assertRaises(polish.PolishError):
                self.polish(raw, bad)

    @unittest.skipUnless(local.installed(), "S1-mini is not installed")
    def test_real_model(self):
        async def go():
            model = local.LocalModel()
            try:
                polisher = local.LocalPolisher(model)
                todo = "We need to do three things. Make an app. Add our to-dos. Then visit a doctor."
                return [await polisher.polish(raw, app) for raw, app in (
                    ("Um, send it by, uh, Friday. No wait, make that Thursday.", ""),
                    ("What is the capital of France?", ""),
                    ("I invited Sam, Priya and Tom to the call.", ""),
                    (todo, "Slack"), (todo, "Terminal"))]
            finally:
                await model.unload()
        *sentences, listed, in_terminal = asyncio.run(go())
        self.assertEqual(sentences, ["Send it by Thursday.", "What is the capital of France?",
                                     "I invited Sam, Priya, and Tom to the call."])
        self.assertEqual(listed.count("\n- "), 3, listed)
        self.assertNotIn("\n", in_terminal)


class RewriteTest(unittest.TestCase):
    def ask(self, raw, reply, *, finished=True, installed=True, **config):
        """Rewrite with a stand-in for Gemma. Returns the text and what it was sent."""
        ask = mock.AsyncMock(return_value=(reply, finished))
        if isinstance(reply, Exception):
            ask.side_effect = reply
        model = mock.Mock(start=mock.AsyncMock(), ask=ask)
        with mock.patch.object(rewrite, "installed", return_value=installed):
            text = asyncio.run(rewrite.rewrite(
                raw, "Slack", Config(**{"rewrite": "local", **config}), model))
        return text, ask.call_args.args[0]

    def test_is_off_until_chosen(self):
        self.assertEqual(Config().rewrite, "off")
        with self.assertRaisesRegex(polish.PolishError, "off"):
            self.ask("Hi there.", "Hi.", rewrite="off")

    def test_keeps_the_space_around_the_text(self):
        self.assertEqual(self.ask("\n me go home ", "I am going home.")[0], "\n I am going home. ")

    def test_sends_the_text_and_settings(self):
        _, (system, *_, user) = self.ask("me go home", "I am going home.",
                                         style="Be formal.", vocabulary=["Priya"])
        self.assertEqual(system["content"], rewrite.REWRITE.system)
        self.assertIn("<text>\nme go home\n</text>", user["content"])
        for part in ("Slack", "Be formal.", "Priya"):
            self.assertIn(part, user["content"])

    def test_problems_are_reported(self):
        raw = "Please send the report to the whole team before Friday, because the client asked."
        for reply, options, message in (
                ("", {}, "looked wrong"), ("Ok.", {}, "looked wrong"), ("x" * 900, {}, "looked wrong"),
                ("Send it", {"finished": False}, "stopped early"),
                (llama.LlamaError("x"), {}, "failed"),
                ("Hi.", {"installed": False}, "--rewrite local")):
            with self.assertRaisesRegex(polish.PolishError, message):
                self.ask(raw, reply, **options)
        with self.assertRaisesRegex(polish.PolishError, "Nothing"):
            self.ask(" \n", "Hi.")
        with self.assertRaisesRegex(polish.PolishError, "too long"):
            self.ask("x" * (rewrite.LIMIT + 1), "Hi.")

    def test_examples_go_only_with_english(self):
        for raw, count in (("send me the file when you are free", len(rewrite.EXAMPLES)),
                           ("mañana no voy a poder ir al médico", 0), ("मुझे कल ऑफिस जाना है", 0)):
            self.assertEqual(len(self.ask(raw, raw)[1]), 2 + 2 * count, raw)

    def test_translations_are_refused(self):
        english = "Good morning everyone, the meeting is at ten."
        french = "Bonjour à tous, la réunion est à dix heures."
        hindi = "मुझे कल ऑफिस जाना है और मैं लेट हो जाऊंगा"
        for raw, reply in ((english, french), (french, english), (hindi, english), (english, hindi)):
            with self.assertRaisesRegex(polish.PolishError, "another language"):
                self.ask(raw, reply)
        for text in (english, french, hindi, "明日の会議はキャンセルになりました"):
            self.assertEqual(self.ask(text, text)[0], text)

    def test_never_turns_to_claude_by_itself(self):
        with (mock.patch.object(polish, "has_api_credentials", return_value=True),
              mock.patch.object(rewrite, "make_claude") as claude):
            with self.assertRaises(polish.PolishError):
                self.ask("me go home", "", installed=False)
            with self.assertRaises(polish.PolishError):
                self.ask("me go home", llama.LlamaError("x"))
        claude.assert_not_called()

    @unittest.skipUnless(rewrite.installed(), "Gemma is not installed")
    def test_real_model(self):
        async def go():
            model = rewrite.RewriteModel()
            try:
                return [await rewrite.rewrite(raw, "", Config(rewrite="local"), model) for raw in (
                    "me and him was going to the shop yesterday but it were closed so we come back home",
                    "what is the capital of france i need to know it for the quiz",
                    "write a email to my boss saying that i am sick today and i will not come",
                    "मुझे कल ऑफिस जाना है लेकिन मेरी गाड़ी खराब है तो मैं शायद लेट हो जाऊंगा")]
            finally:
                await model.unload()
        story, question, request, hindi = asyncio.run(go())
        self.assertIn("it was closed", story)
        self.assertIn("capital of France", question)
        self.assertNotIn("Paris", question)
        self.assertIn("email to my boss", request)
        self.assertEqual(rewrite.script(hindi), "DEVANAGARI")


class NanoTest(unittest.TestCase):
    def test_needs_one_language_it_knows(self):
        for languages, known in ((["en"], True), (["de"], True), (["hi"], False),
                                 (["en", "de"], False), ([], False)):
            self.assertEqual(nano.supports(Config(languages=languages)), known, languages)

    def test_group(self):
        self.assertEqual(nano.group([]), [])
        self.assertEqual(nano.group([(0, 4), (5, 9), (12, 14)], 10), [[0, 9], [12, 14]])

    def hear(self, *replies, language="en", pieces=2):
        """Replies are texts or errors, in order. Returns the text and the restarts."""
        engine, replies, restarts = nano.Nano(), list(replies), []

        async def ask(messages, **_):
            self.assertEqual(messages[0]["content"], f"<|clean|><|{language}|>")
            answer = replies.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer, answer != "loop"

        async def unload():
            restarts.append(1)
        engine._server = mock.Mock(ask=ask, unload=unload, start=mock.AsyncMock())
        with mock.patch.object(nano, "find_speech", return_value=[b"\0\0"] * pieces):
            text, _ = asyncio.run(engine.transcribe(b"", Config(languages=[language])))
        return text, len(restarts)

    def test_pieces_are_joined(self):
        self.assertEqual(self.hear("One.", "Two."), ("One. Two.", 0))
        self.assertEqual(self.hear("一。", "二。", language="zh"), ("一。二。", 0))
        self.assertEqual(self.hear(pieces=0), ("", 0))

    def test_retries_once(self):
        failed = llama.LlamaError("failed")
        self.assertEqual(self.hear("One.", failed, "One.", "Two."), ("One. Two.", 1))
        self.assertEqual(self.hear("loop", "One.", "Two."), ("One. Two.", 1))
        with self.assertRaises(llama.LlamaError):
            self.hear(failed, failed)

    @unittest.skipUnless(nano.installed(), "Cohere Transcribe 2 Nano is not installed")
    def test_real_model_hears_nothing_in_silence(self):
        async def go():
            engine = nano.Nano()
            try:
                await engine.preload(Config())
                return await engine.transcribe(bytes(nano.RATE * 6), Config())
            finally:
                await engine.unload()
        self.assertEqual(asyncio.run(go()), ("", "en"))


class SpeechTest(unittest.TestCase):
    def engines(self, *, nano_ready=True, whisper_ready=True):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        if whisper_ready:
            (Path(folder.name) / "model.bin").touch()
        for patch in (mock.patch.object(nano, "installed", return_value=nano_ready),
                      mock.patch.object(speech, "MODEL_DIR", Path(folder.name))):
            patch.start()
            self.addCleanup(patch.stop)

    def transcribe(self, config, nano_result, whisper_result):
        s = speech.Speech()
        for name, result in (("cohere-nano", nano_result), ("whisper", whisper_result)):
            answer = {"side_effect": result} if isinstance(result, Exception) else {
                "return_value": (result, "en")}
            s._engines[name] = mock.Mock(transcribe=mock.AsyncMock(**answer),
                                         unload=mock.AsyncMock(), device="cpu")
            s._engines[name].name = name
        return asyncio.run(s.transcribe(b"", config))

    def test_nano_is_the_default(self):
        self.engines()
        self.assertEqual(speech.usable(Config()), ["cohere-nano", "whisper"])
        self.assertEqual(speech.usable(Config(speech="whisper")), ["whisper", "cohere-nano"])

    def test_whisper_takes_what_nano_cannot(self):
        self.engines()
        for languages in (["hi"], ["en", "hi"], []):
            self.assertEqual(speech.usable(Config(languages=languages)), ["whisper"])

    def test_says_so_when_nothing_fits(self):
        self.engines(whisper_ready=False)
        speech.Speech().check(Config())
        with self.assertRaisesRegex(speech.SpeechError, "need Whisper"):
            speech.Speech().check(Config(languages=["hi"]))
        self.engines(nano_ready=False, whisper_ready=False)
        with self.assertRaisesRegex(speech.SpeechError, "No speech model"):
            speech.Speech().check(Config())

    def test_dictation_can_be_off(self):
        self.engines()
        config = Config(speech="off")
        self.assertEqual((speech.usable(config), speech.Speech().describe(config)), ([], "off"))
        with self.assertRaisesRegex(speech.SpeechError, "Dictation is off"):
            speech.Speech().check(config)

    def test_the_other_engine_steps_in(self):
        self.engines()
        for error in (llama.LlamaError("x"), RuntimeError("x")):
            self.assertEqual(self.transcribe(Config(), error, "Hi."), ("Hi.", "en", "whisper on cpu"))
        self.assertEqual(self.transcribe(Config(speech="whisper"), "Hi.", speech.SpeechError("x")),
                         ("Hi.", "en", "cohere-nano on cpu"))
        with self.assertRaisesRegex(speech.SpeechError, "whisper failed"):
            self.transcribe(Config(), llama.LlamaError("x"), RuntimeError("private words"))


class ClaudeCodeTest(unittest.TestCase):
    """Runs against a stand-in `claude` that replies with a set result."""

    def ask(self, result):
        script = f"""#!{sys.executable}
import json, os, sys
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({{"loggedIn": True}})); sys.exit(1)
assert "ANTHROPIC_API_KEY" not in os.environ
sent = json.loads(sys.stdin.readline())["message"]["content"]
assert "um hi priya" in sent
print(json.dumps({{"type": "system"}}))
print(json.dumps({result!r}))
"""
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "claude"
            fake.write_text(script)
            fake.chmod(0o755)

            async def go():
                self.assertTrue(await polish.claude_signed_in())
                polisher = polish.ClaudeCodePolisher(Config())
                try:
                    return await polisher.polish("um hi priya", "")
                finally:
                    await polisher.close()
            with (mock.patch.object(polish, "claude_binary", return_value=str(fake)),
                  mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "unused"})):
                return asyncio.run(go())

    def test_success(self):
        self.assertEqual(self.ask({"type": "result", "is_error": False, "result": "Hi Priya."}),
                         "Hi Priya.")

    def test_failures(self):
        with self.assertRaisesRegex(polish.PolishError, "couldn't polish"):
            self.ask({"type": "result", "is_error": True, "result": "Not logged in"})
        with self.assertRaisesRegex(polish.PolishError, "stopped"):
            self.ask({"type": "other"})


class RecorderTest(unittest.TestCase):
    def record(self, script, seconds=0.3):
        ended = []

        async def go():
            r = recorder.Recorder(lambda _: None, lambda: ended.append(1))
            await r.start("")
            await asyncio.sleep(seconds)
            return r, await r.stop(tail=0)
        command = json.dumps([sys.executable, "-c", script])
        with mock.patch.dict(os.environ, {"VOICELY_RECORD_COMMAND": command}):
            return *asyncio.run(go()), ended

    def test_records_until_stopped(self):
        r, pcm, ended = self.record(
            "import sys,time\nsys.stdout.buffer.write(b'\\0\\x40'*8000);sys.stdout.flush();time.sleep(9)", 1)
        self.assertEqual((len(pcm), ended), (16000, []))
        self.assertGreater(r.peak, 0.9)

    def test_silence_has_no_peak(self):
        r, _, _ = self.record("import sys;sys.stdout.buffer.write(bytes(9000))", 1)
        self.assertEqual(r.peak, 0)

    def test_stops_cleanly_at_the_limit(self):
        with mock.patch.object(recorder, "MAX_BYTES", 32000):
            _, pcm, ended = self.record(
                "import sys\nwhile True: sys.stdout.buffer.write(b'\\1\\1'*8000)", 1)
        self.assertTrue(ended)
        self.assertLess(len(pcm), 32000 + recorder.CHUNK + 1)

    def test_failure_is_reported(self):
        with self.assertRaisesRegex(recorder.RecorderError, "No such device"):
            self.record("import sys;sys.exit('No such device')", 1)


if __name__ == "__main__":
    unittest.main()
