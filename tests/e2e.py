"""Driver for e2e.sh. Runs inside the test session with the system Python."""
import json
import os
import subprocess
import sys
import time

import gi

if len(sys.argv) > 1:  # child: a window that writes down its text and key presses
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk
    app_id, out = sys.argv[1:]

    def activate(app):
        window = Gtk.ApplicationWindow(application=app, default_width=700, default_height=300)
        secret = app_id.endswith("Password")
        view, keys = Gtk.PasswordEntry() if secret else Gtk.TextView(), []
        window.set_child(view)
        mask = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
        controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        controller.connect("key-pressed", lambda _c, key, _code, state: keys.append(
            Gtk.accelerator_name(key, state & mask)))
        view.add_controller(controller)

        def dump():
            buffer = None if secret else view.get_buffer()
            text = view.get_text() if secret else buffer.get_text(*buffer.get_bounds(), False)
            with open(out + ".new", "w") as f:
                json.dump({"text": text, "keys": keys}, f)
            os.replace(out + ".new", out)
            return True
        GLib.timeout_add(100, dump)
        window.present()

    application = Gtk.Application(application_id=app_id)
    application.connect("activate", activate)
    sys.exit(application.run([]))

from gi.repository import Gio, GLib  # noqa: E402

WORK, PART = os.environ["WORK"], os.environ["PART"]
SERVICE = ("io.github.anasnew99.Voicely", "/io/github/anasnew99/Voicely", "io.github.anasnew99.Voicely")
REMOTE = "org.gnome.Mutter.RemoteDesktop"
KEYS = {"super": 125, "z": 44, "esc": 1, "enter": 28,
        "shift": 42, "left": 105, "right": 106}
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
states, failures = [], []


def call(name, path, interface, method, args=None):
    return bus.call_sync(name, path, interface, method, args, None, 0, 10000, None).unpack()


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        while GLib.MainContext.default().iteration(False):
            pass
        time.sleep(0.02)


def wait(what, condition, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        pump(0.05)
        try:
            if result := condition():
                return result
        except (GLib.Error, OSError, ValueError):
            pass
    sys.exit(f"Timed out waiting for {what}; states: {states}")


def check(what, ok, detail=""):
    print("ok  " if ok else "FAIL", what, "" if ok else detail)
    if not ok:
        failures.append(what)


def js(code):
    return call("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval",
                GLib.Variant("(s)", (code,)))[1]


def key(name, down):
    call(REMOTE, session, REMOTE + ".Session", "NotifyKeyboardKeycode",
         GLib.Variant("(ub)", (KEYS[name], down)))


def shortcut(hold=0.0):
    key("super", True)
    pump(0.05)
    key("z", True)
    pump(0.05)
    key("z", False)
    pump(hold)
    key("super", False)


def tap(name):
    key(name, True)
    key(name, False)
    pump(0.05)


def mic(button="mic"):
    """Centre of the microphone button, or None while it is hidden."""
    return json.loads(json.loads(js(
        "(() => { const a = Main.extensionManager.lookup('voicely@anasnew99.github.io')"
        f".stateObj._buttons?.{button}; if (!a?.mapped) return 'null';"
        "const [x, y] = a.get_transformed_position();"
        "return JSON.stringify([x + a.width / 2, y + a.height / 2]); })()")))


def rewrite_button():
    return mic("rewrite")


def cursor():
    """Text cursor as the extension sees it, and the top of the window."""
    return json.loads(json.loads(js(
        "(() => { const c = Main.extensionManager.lookup('voicely@anasnew99.github.io')"
        ".stateObj._buttons._cursor; return JSON.stringify({...c,"
        "top: global.display.focus_window.get_frame_rect().y}); })()")))


def click(target):
    for _ in range(80):  # relative, because absolute motion needs a screen cast
        x, y, _mask = json.loads(js("global.get_pointer()"))
        dx, dy = target[0] - x, target[1] - y
        if abs(dx) < 3 and abs(dy) < 3:
            break
        call(REMOTE, session, REMOTE + ".Session", "NotifyPointerMotionRelative",
             GLib.Variant("(dd)", (dx / 2, dy / 2)))
        pump(0.02)
    for down in (True, False):
        call(REMOTE, session, REMOTE + ".Session", "NotifyPointerButton",
             GLib.Variant("(ib)", (0x110, down)))
        pump(0.05)


def clipboard():
    js("globalThis._c = null; imports.gi.St.Clipboard.get_default()"
       ".get_text(1, (c, text) => { globalThis._c = text; })")
    pump(0.3)
    return json.loads(js("globalThis._c"))


def open_window(app_id):
    out = f"{WORK}/{app_id}.json"
    process = subprocess.Popen([sys.executable, __file__, app_id, out])
    wait(app_id, lambda: app_id in js("global.display.focus_window?.get_wm_class()"))
    pump(0.5)
    return process, lambda: json.load(open(out))


def dictate(hold=None):
    states.clear()
    if hold:
        shortcut(hold)
    else:
        shortcut()
        pump(3.5)
        shortcut()
    wait("the dictation to finish", lambda: states and states[-1][0] in ("idle", "error"), 40)
    pump(1.2)


EXTENSION = "Main.extensionManager.lookup('voicely@anasnew99.github.io').stateObj"


def test_rewriting():
    window, seen = open_window("org.test.Editor")
    js("imports.gi.St.Clipboard.get_default().set_text(1, 'copied earlier')")
    dictate(hold=4)
    before = seen()["text"]
    check("a dictation can be rewritten", rewrite_button())
    states.clear()
    if spot := rewrite_button():
        click(spot)
        wait("the rewrite", lambda: states and states[-1][0] in ("idle", "error"))
        pump(1.2)
    check("the new text replaces it", seen()["text"] == before.upper() != before, (seen()["text"], states))
    check("the clipboard is put back again", clipboard() == "copied earlier", clipboard())
    check("the rewrite button goes away", rewrite_button() is None)

    dictate()
    tap("z")
    pump(2.5)
    before = seen()["text"]
    check("no rewrite button without a selection", rewrite_button() is None)
    key("shift", True)
    for _ in range(6):
        tap("left")
    key("shift", False)
    pump(1)
    check("selected text can be rewritten", rewrite_button())
    tap("right")
    pump(0.6)
    check("not once it is unselected", rewrite_button() is None)
    key("shift", True)
    for _ in range(6):
        tap("left")
    key("shift", False)
    pump(1)
    states.clear()
    if spot := rewrite_button():
        click(spot)
        pump(0.4)
        tap("esc")
        pump(1.5)
    check("Esc stops a rewrite", states and states[-1][0] == "idle" and seen()["text"] == before, states)
    pump(1.5)
    states.clear()
    if spot := rewrite_button():
        click(spot)
        wait("the rewrite", lambda: states and states[-1][0] in ("idle", "error"))
        pump(1.2)
    check("only the selection changes",
          seen()["text"] == before[:-6] + before[-6:].upper() != before, (before, seen()["text"], states))

    before = seen()["text"]
    js(EXTENSION + "._typed = 'not what is there'; " + EXTENSION + "._buttons.pasted(true)")
    pump(1)
    states.clear()
    if spot := rewrite_button():
        click(spot)
        pump(2.5)
    check("other text is never replaced", spot and not states and seen()["text"] == before,
          (spot, states, seen()["text"]))
    wait("the notice to go", lambda: js(EXTENSION + "._state") == '"idle"')

    js(EXTENSION + "._buttons._cursor = null; " + EXTENSION + "._buttons.pasted(true)")
    pump(1)
    check("apps that hide their cursor get the button at the bottom",
          mic() is None and (rewrite_button() or [0, 0])[1] > 700, rewrite_button())
    tap("left")
    tap("right")
    pump(1)

    config = f"{WORK}/config/voicely/config.toml"
    with open(config) as f:
        on = f.read()
    with open(config, "w") as f:
        f.write(on.replace("claude-code", "off"))
    key("shift", True)
    tap("left")
    key("shift", False)
    pump(1)
    check("there is no rewrite button when it is off", rewrite_button() is None and mic())
    with open(config, "w") as f:
        f.write(on.replace('speech = "', 'speech = "off" # "'))
    key("shift", True)
    tap("left")
    key("shift", False)
    pump(1)
    check("without dictation there is only the rewrite button", mic() is None and rewrite_button(),
          (mic(), rewrite_button()))
    states.clear()
    shortcut()
    pump(1)
    check("and the shortcut says that dictation is off",
          states and states[-1][0] == "error" and "Dictation is off" in states[-1][1], states)
    wait("the notice to go", lambda: js(EXTENSION + "._state") == '"idle"')
    with open(config, "w") as f:
        f.write(on)
    tap("right")
    window.kill()


wait("the shell", lambda: call(REMOTE, "/org/gnome/Mutter/RemoteDesktop",
                               "org.freedesktop.DBus.Peer", "Ping") == (), 30)
bus.signal_subscribe(SERVICE[0], None, "State", None, None, 0,
                     lambda *a: states.append(a[5].unpack()))
session, = call(REMOTE, "/org/gnome/Mutter/RemoteDesktop", REMOTE, "CreateSession")
call(REMOTE, session, REMOTE + ".Session", "Start")
wait("the extension", lambda: js("Main.extensionManager.lookup('voicely@anasnew99.github.io')?.state") == "1")
wait("the service", lambda: call(*SERVICE, "Status"))
js("Main.overview.hide()")
pump(1)
if PART != "dictation":
    test_rewriting()
    pump(0.5)
if PART == "rewriting":
    sys.exit(1 if failures else 0)

window, seen = open_window("org.test.Editor")
check("a focused text field gets a microphone button", mic())
spot, line = mic(), cursor()
check("the button is just above the line, inside the window",
      spot and line["top"] + 13 <= spot[1] < line["y"] - 13, (spot, line))
settings = "Main.extensionManager.lookup('voicely@anasnew99.github.io').stateObj._settings"
js(settings + ".set_boolean('mic-button', false)")
check("the button can be turned off", mic() is None, mic())
js(settings + ".set_boolean('mic-button', true)")
pump(0.6)
check("and back on", mic())
js("imports.gi.St.Clipboard.get_default().set_text(1, 'copied earlier')")
dictate(hold=4)
print("    heard:", seen()["text"])
check("hold and release types the text", seen()["text"].strip() and states[-1][0] == "idle", states)
check("clipboard is put back", clipboard() == "copied earlier", clipboard())

before = seen()["text"]
dictate()
check("tap, then tap again types the text", len(seen()["text"]) > len(before), states)

pump(2.2)
check("the microphone button returns after a pause", mic())
before = seen()["text"]
states.clear()
if spot := mic():
    click(spot)
    pump(3.5)
    check("the button stays while listening", mic() == spot, mic())
    check("clicking it keeps the text field focused",
          "org.test.Editor" in js("global.display.focus_window?.get_wm_class()"))
    click(spot)
    wait("the dictation to finish", lambda: states and states[-1][0] in ("idle", "error"), 40)
    pump(1.2)
check("clicking the button dictates", len(seen()["text"]) > len(before), states)
pump(2.2)
key("z", True)
key("z", False)
pump(0.4)
check("the button hides while typing", mic() is None, mic())

before = seen()["text"]
states.clear()
shortcut()
pump(3.5)
for _ in range(2):  # the second press comes while the text is being prepared
    key("enter", True)
    key("enter", False)
    pump(0.2)
wait("the dictation to finish", lambda: states and states[-1][0] in ("idle", "error"), 40)
pump(1.2)
check("Enter finishes the dictation",
      len(seen()["text"]) > len(before) and states[-1][0] == "idle", states)
check("without reaching the app", "Return" not in seen()["keys"], seen()["keys"])
key("enter", True)
key("enter", False)
pump(0.4)
check("Enter works normally afterwards", seen()["keys"][-1] == "Return", seen()["keys"])

before = seen()["text"]
states.clear()
shortcut()
pump(1)
key("esc", True)
key("esc", False)
pump(1.5)
check("Esc discards the dictation", states[-1][0] == "idle" and seen()["text"] == before, states)
key("esc", True)
key("esc", False)
pump(0.4)
check("Esc works normally afterwards", seen()["keys"][-1] == "Escape", seen()["keys"])
window.kill()
pump(0.5)

window, seen = open_window("org.test.Password")
pump(0.5)
check("a password field gets no button", mic() is None, mic())
window.kill()
pump(0.5)

window, seen = open_window("org.test.Terminal")
pump(0.5)
check("a terminal gets no button", mic() is None, mic())
dictate()
check("terminals get Ctrl+Shift+V", seen()["keys"][-1].lower() == "<shift><control>v", seen()["keys"])
window.kill()
pump(0.5)

dictate()
check("with no window, the text is left on the clipboard",
      states and clipboard() != "copied earlier", clipboard())

states.clear()
shortcut()
pump(1)
js("Main.extensionManager.disableExtension('voicely@anasnew99.github.io')")
pump(1)
check("locking the screen stops listening",
      states[-1][0] == "idle" and not json.loads(call(*SERVICE, "Status")[0])["busy"], states)
sys.exit(1 if failures else 0)
