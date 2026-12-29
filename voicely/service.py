"""Background service. The GNOME extension drives it over the session bus."""
import asyncio
import json
import logging
import signal as signals
import time

from dbus_fast import BusType, NameFlag, RequestNameReply
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, method, signal

from . import config as settings, rewrite
from .local import LocalModel
from .polish import PolishError, choose_backend, make_polisher
from .recorder import RATE, Recorder, RecorderError
from .speech import Speech, SpeechError

log = logging.getLogger("voicely")
BUS_NAME = "io.github.anasnew99.Voicely"
PATH = "/io/github/anasnew99/Voicely"


class Dictation:
    """One recording, from key press to finished text."""

    def __init__(self, service, app):
        self.service, self.app = service, app
        self.config, self.problem = settings.load()
        self.recorder = Recorder(service.Level, self._ended)
        self.setup = self.finishing = None
        self.english_only = False

    def _ended(self):
        self.service.finish(self)

    async def begin(self):
        # Say so now, not after the user has spoken.
        self.service.speech.check(self.config)
        await self.recorder.start(self.config.microphone)
        # Get both engines ready while the user is still talking.
        self.setup = asyncio.create_task(self._prepare())

    async def _prepare(self):
        load = asyncio.create_task(self.service.speech.preload(self.config))
        try:
            backend, _ = await choose_backend(self.config)
            polisher = (make_polisher(backend, self.config, self.service.local_model)
                        if backend else None)
            self.english_only = backend == "local"
        finally:
            await asyncio.gather(load, return_exceptions=True)  # transcribe() reports it
        return polisher

    def deliver(self, text):
        self.service.Result(text)

    async def finish(self):
        """Return (text, notice)."""
        polisher = None
        try:
            pcm = await self.recorder.stop()
            began = time.monotonic()
            if self.recorder.peak == 0:
                return "", "No sound from the microphone"
            if len(pcm) < RATE * 2 * 0.3:
                return "", "Too short"
            self.service.State("transcribing", "")
            raw, language, engine = await self.service.speech.transcribe(pcm, self.config)
            heard = time.monotonic()
            if not raw:
                return "", "Didn't catch any words"
            polisher = await self.setup
            text, notice = raw, self.problem or ""
            if polisher and not (self.english_only and language != "en"):
                self.service.State("polishing", "")
                try:
                    text = await polisher.polish(raw, self.app)
                except PolishError as e:
                    notice = f"{e}. Typed without polish"
            if not text:
                return "", "Didn't catch any words"
            log.info("%.1fs of audio: speech %.2fs (%s), polish %.2fs",
                     len(pcm) / RATE / 2, heard - began, engine,
                     time.monotonic() - heard)
            return text + (" " if self.config.trailing_space else ""), notice
        finally:
            await self._close(polisher)

    async def _close(self, polisher):
        if not polisher and self.setup:
            try:
                polisher = await self.setup
            except Exception as e:
                log.warning("setup failed: %s", e)
        if polisher:
            await polisher.close()

    async def cancel(self):
        if self.finishing:
            self.finishing.cancel()
            return
        try:
            await self.recorder.stop(tail=0)
        except RecorderError:
            pass
        await self._close(None)


class Rewriting:
    """Text the user asked to have rewritten."""

    def __init__(self, service, text, app):
        self.service, self.text, self.app = service, text, app
        self.config, self.problem = settings.load()
        self.finishing = None

    def deliver(self, text):
        self.service.Rewritten(text)

    async def finish(self):
        """Return (text, notice). Without text, the user's own stays as it is."""
        began = time.monotonic()
        try:
            text = await rewrite.rewrite(
                self.text, self.app, self.config, self.service.rewrite_model)
        except PolishError as e:
            return "", str(e)
        log.info("rewrote %d characters in %.2fs", len(self.text), time.monotonic() - began)
        return text, self.problem or ""

    async def cancel(self):
        self.finishing.cancel()


class Service(ServiceInterface):
    def __init__(self):
        super().__init__(BUS_NAME)
        self.speech = Speech()
        self.local_model = LocalModel()
        self.rewrite_model = rewrite.RewriteModel()
        self._idle = None
        self.current = None
        self._tasks = set()

    def spawn(self, coroutine):
        task = asyncio.get_running_loop().create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    @method()
    async def Start(self, app: "s") -> "b":
        if self.current:
            return False
        self.current = dictation = Dictation(self, app)
        self._keep_loaded()
        try:
            await dictation.begin()
        except (RecorderError, SpeechError) as e:
            self.current = None
            self.State("error", str(e))
            return False
        if self.current is dictation and not dictation.finishing:
            self.State("listening", "")
        return True

    @method()
    def Stop(self):
        if self.current:
            self.finish(self.current)

    @method()
    async def Cancel(self):
        dictation, self.current = self.current, None
        if dictation:
            self.State("idle", "")
            await dictation.cancel()
            self._rest(dictation)

    @method()
    def Offers(self) -> "bb":
        """Whether dictation and rewriting are on. Problems are reported on use."""
        config, _ = settings.load()
        return [config.speech != "off", config.rewrite != "off"]

    @method()
    def Rewrite(self, text: "s", app: "s") -> "b":
        if self.current:
            return False
        self.current = job = Rewriting(self, text, app)
        self._keep_loaded()
        self.State("rewriting", "")
        self.finish(job)
        return True

    @method()
    async def Status(self) -> "s":
        config, problem = settings.load()
        backend, reason = await choose_backend(config)
        rewriter, rewrite_problem = await rewrite.choose_backend(config)
        return json.dumps({
            "busy": bool(self.current),
            "speech_model": self.speech.describe(config),
            "polish": backend or "off",
            "polish_off_because": reason,
            "rewrite": config.rewrite,
            "rewrite_problem": "" if rewriter or config.rewrite == "off" else rewrite_problem,
            "model": config.model,
            "config_problem": problem,
        })

    @signal()
    def State(self, name, detail) -> "ss":
        return [name, detail]

    @signal()
    def Level(self, value) -> "d":
        return value

    @signal()
    def Result(self, text) -> "s":
        return text

    @signal()
    def Rewritten(self, text) -> "s":
        return text

    def finish(self, dictation):
        if dictation is self.current and not dictation.finishing:
            dictation.finishing = self.spawn(self._finish(dictation))

    async def _finish(self, dictation):
        text = notice = ""
        try:
            text, notice = await dictation.finish()
        except (RecorderError, SpeechError) as e:
            log.error("%s", e)
            notice = str(e)
        except asyncio.CancelledError:
            return
        except Exception:
            log.exception("%s failed", type(dictation).__name__)
            notice = "Something went wrong. See: journalctl --user -u voicely"
        if self.current is not dictation:
            return  # cancelled
        self.current = None
        self._rest(dictation)
        if text:
            dictation.deliver(text)
        self.State("error" if notice else "idle", notice)

    def _rest(self, dictation):
        if not self.current:
            self._keep_loaded()
            self._idle = asyncio.get_running_loop().call_later(
                dictation.config.idle_unload_minutes * 60, lambda: self.spawn(self.unload()))

    def _keep_loaded(self):
        if self._idle:
            self._idle.cancel()
            self._idle = None

    async def unload(self):
        self._keep_loaded()
        await asyncio.gather(self.speech.unload(), self.local_model.unload(),
                             self.rewrite_model.unload())


async def run():
    bus = await MessageBus(bus_type=BusType.SESSION).connect()
    service = Service()
    bus.export(PATH, service)
    if await bus.request_name(BUS_NAME, NameFlag.DO_NOT_QUEUE) != RequestNameReply.PRIMARY_OWNER:
        raise SystemExit("Voicely is already running")
    stop = asyncio.Event()
    for s in (signals.SIGINT, signals.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(s, stop.set)
    done = asyncio.create_task(bus.wait_for_disconnect())
    await asyncio.wait([done, asyncio.create_task(stop.wait())],
                       return_when=asyncio.FIRST_COMPLETED)
    if service.current:
        await service.current.cancel()
    await service.unload()


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    asyncio.run(run())
