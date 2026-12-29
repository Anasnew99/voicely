// Hotkey, on-screen pill and pasting. Recording, speech-to-text and Claude
// live in the background service, reached over the session bus.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {MicButton} from './micButton.js';

const BUS_NAME = 'io.github.anasnew99.Voicely';
const PATH = '/io/github/anasnew99/Voicely';

const TAP_MS = 350;             // a shorter press means "keep listening"
const RESTORE_CLIPBOARD_MS = 800;
const NOTICE_MS = 3500;
const BARS = 7;
const BAR_MIN = 4;
const BAR_MAX = 20;

const MODIFIERS =
    Clutter.ModifierType.CONTROL_MASK | Clutter.ModifierType.MOD1_MASK |
    Clutter.ModifierType.MOD4_MASK | Clutter.ModifierType.SUPER_MASK |
    Clutter.ModifierType.SHIFT_MASK;

// Terminals paste with Ctrl+Shift+V, and get no microphone button.
const TERMINALS = ['terminal', 'ptyxis', 'kgx', 'gnome.console', 'konsole', 'kitty',
    'alacritty', 'wezterm', 'ghostty', 'tilix', 'terminator', 'xterm', 'foot'];

const LABELS = {listening: 'Listening', transcribing: 'Transcribing', polishing: 'Polishing'};

function isTerminal(window) {
    const wmClass = (window.get_wm_class() ?? '').toLowerCase();
    return TERMINALS.some(t => wmClass.includes(t));
}

export default class VoicelyExtension extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._state = 'idle';
        this._timers = new Set();
        this._keysBound = false;
        this._keyboard = Clutter.get_default_backend().get_default_seat()
            .create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        this._buildPill();
        this._mic = new MicButton({
            isAllowed: window => !isTerminal(window),
            onClick: () => this._onMicClicked(),
        });
        const updateMic = () => this._mic.setEnabled(this._settings.get_boolean('mic-button'));
        this._settings.connectObject('changed::mic-button', updateMic, this);
        updateMic();
        this._subscription = Gio.DBus.session.signal_subscribe(
            BUS_NAME, BUS_NAME, null, PATH, null, Gio.DBusSignalFlags.NONE,
            (_bus, _sender, _path, _iface, name, args) => this._onSignal(name, args.deepUnpack()));
        this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, BUS_NAME,
            Gio.BusNameWatcherFlags.NONE, null, () => {
                if (this._state !== 'idle')
                    this._setState('error', 'Dictation service stopped');
            });
        Main.wm.addKeybinding('dictate', this._settings,
            Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, Shell.ActionMode.NORMAL,
            () => this._onHotkey());
    }

    disable() {
        // Also runs when the screen locks: never keep listening behind it.
        if (this._state !== 'idle')
            this._call('Cancel');
        Main.wm.removeKeybinding('dictate');
        this._bindKeys(false);
        for (const id of this._timers)
            GLib.source_remove(id);
        this._timers.clear();
        this._restoreClipboard = null;
        this._settings.disconnectObject(this);
        this._mic.destroy();
        this._mic = null;
        Gio.DBus.session.signal_unsubscribe(this._subscription);
        Gio.bus_unwatch_name(this._watch);
        this._pill.destroy();
        this._pill = this._bars = this._label = this._keyboard = this._settings = null;
    }

    // --- microphone button ----------------------------------------------

    _onMicClicked() {
        if (this._state === 'listening') {
            this._call('Stop');
        } else if (this._start()) {
            this._label.text = 'Listening · press Enter to finish';
        }
    }

    // --- hotkey ---------------------------------------------------------

    _onHotkey() {
        if (this._state === 'listening') {
            this._call('Stop');
            return;
        }
        if (!this._start())
            return;

        const pressed = GLib.get_monotonic_time();
        this._every(20, () => {
            if (this._state !== 'listening')
                return false;
            if (this._modifiersHeld())
                return true;
            // Released. A quick tap keeps listening until the next press.
            if (GLib.get_monotonic_time() - pressed > TAP_MS * 1000)
                this._call('Stop');
            else
                this._label.text = 'Listening · press Enter to finish';
            return false;
        });
    }

    _start() {
        if (this._state !== 'idle' && this._state !== 'error')
            return false;
        const window = global.display.focus_window;
        // The service keeps text for terminals on one line, whatever their name.
        let app = '';
        if (window) {
            app = isTerminal(window) ? 'Terminal'
                : Shell.WindowTracker.get_default().get_window_app(window)?.get_name() ?? '';
        }
        this._setState('listening');
        this._call('Start', new GLib.Variant('(s)', [app]));
        return true;
    }

    _modifiersHeld() {
        return (global.get_pointer()[2] & MODIFIERS) !== 0;
    }

    // Esc and Enter belong to the dictation while there is one.
    _bindKeys(on) {
        if (on === this._keysBound)
            return;
        this._keysBound = on;
        const keys = {
            cancel: () => {
                this._call('Cancel');
                this._setState('idle');
            },
            // Later presses do nothing until the text is typed: in a chat they
            // would send the message without it.
            finish: () => {
                if (this._state === 'listening')
                    this._call('Stop');
            },
        };
        for (const [name, onPress] of Object.entries(keys)) {
            if (on) {
                Main.wm.addKeybinding(name, this._settings,
                    Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, Shell.ActionMode.NORMAL, onPress);
            } else {
                Main.wm.removeKeybinding(name);
            }
        }
    }

    // --- service --------------------------------------------------------

    _call(name, args = null) {
        Gio.DBus.session.call(BUS_NAME, PATH, BUS_NAME, name, args, null,
            Gio.DBusCallFlags.NONE, 20000, null, (bus, result) => {
                try {
                    bus.call_finish(result);
                } catch (e) {
                    console.error(`Voicely: ${name}: ${e.message}`);
                    if (this._pill && name === 'Start')
                        this._setState('error', "Dictation service isn't running");
                }
            });
    }

    _onSignal(name, args) {
        if (name === 'State')
            this._setState(...args);
        else if (name === 'Level' && this._state === 'listening')
            this._showLevel(args[0]);
        else if (name === 'Result')
            this._insert(args[0]);
    }

    _setState(state, detail = '') {
        const changed = state !== this._state;
        this._state = state;
        this._bindKeys(state in LABELS);
        if (changed) {
            this._mic.setListening(state === 'listening');
            if (state === 'idle')
                this._mic.offer();
        }

        if (state === 'idle') {
            this._pill.hide();
            return;
        }
        if (state === 'error')
            this._later(NOTICE_MS, () => {
                if (this._state === 'error' && this._label.text === detail)
                    this._setState('idle');
            });
        if (!changed && state === 'listening')
            return;

        this._label.text = detail || LABELS[state];
        this._pill.style_class = `voicely-pill ${
            state === 'listening' ? '' : state === 'error' ? 'problem' : 'busy'}`;
        for (const bar of this._bars)
            bar.height = BAR_MIN;
        this._pill.show();
        this._place();
    }

    // --- pill -----------------------------------------------------------

    _buildPill() {
        this._pill = new St.BoxLayout({
            style_class: 'voicely-pill', reactive: false, visible: false});
        const bars = new St.BoxLayout({
            style_class: 'voicely-bars', y_align: Clutter.ActorAlign.CENTER, height: BAR_MAX});
        this._bars = [];
        for (let i = 0; i < BARS; i++) {
            const bar = new St.Widget({
                style_class: 'voicely-bar', height: BAR_MIN, y_align: Clutter.ActorAlign.CENTER,
                y_expand: true});
            bars.add_child(bar);
            this._bars.push(bar);
        }
        this._label = new St.Label({
            style_class: 'voicely-label', y_align: Clutter.ActorAlign.CENTER});
        this._pill.add_child(bars);
        this._pill.add_child(this._label);
        this._pill.connect('notify::width', () => this._place());
        Main.layoutManager.addTopChrome(this._pill);
        this._pill.hide();
    }

    _place() {
        const area = Main.layoutManager.getWorkAreaForMonitor(global.display.get_current_monitor());
        this._pill.set_position(
            Math.round(area.x + (area.width - this._pill.width) / 2),
            Math.round(area.y + area.height - this._pill.height - 28));
    }

    _showLevel(level) {
        const middle = (BARS - 1) / 2;
        this._bars.forEach((bar, i) => {
            const shape = 1 - Math.abs(i - middle) / (BARS + 1);
            const jitter = 0.65 + Math.random() * 0.35;
            bar.ease({
                height: BAR_MIN + (BAR_MAX - BAR_MIN) * Math.min(1, level * shape * jitter),
                duration: 60,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        });
    }

    // --- inserting text -------------------------------------------------

    _insert(text) {
        const clipboard = St.Clipboard.get_default();
        const window = global.display.focus_window;
        if (!window) {
            clipboard.set_text(St.ClipboardType.CLIPBOARD, text);
            this._later(50, () => this._setState('error', 'Copied. Paste it with Ctrl+V'));
            return;
        }
        this._saveClipboard(clipboard, () => {
            clipboard.set_text(St.ClipboardType.CLIPBOARD, text);
            // Held modifiers would turn the paste into a different shortcut.
            let waited = 0;
            this._every(20, () => {
                if (this._modifiersHeld() && (waited += 20) < 3000)
                    return true;
                this._paste(window);
                this._later(RESTORE_CLIPBOARD_MS, () => {
                    this._restoreClipboard?.();
                    this._restoreClipboard = null;
                });
                return false;
            });
        });
    }

    _paste(window) {
        const keys = [Clutter.KEY_Control_L];
        if (isTerminal(window))
            keys.push(Clutter.KEY_Shift_L);
        keys.push(Clutter.KEY_v);
        const send = (key, state) =>
            this._keyboard.notify_keyval(GLib.get_monotonic_time(), key, state);
        keys.forEach(k => send(k, Clutter.KeyState.PRESSED));
        keys.reverse().forEach(k => send(k, Clutter.KeyState.RELEASED));
    }

    // Remember what was copied (text or image) so dictating doesn't lose it.
    _saveClipboard(clipboard, next) {
        if (this._restoreClipboard) {  // the last dictation's copy is still pending
            next();
            return;
        }
        const type = St.ClipboardType.CLIPBOARD;
        const mimes = clipboard.get_mimetypes(type);
        const mime = ['image/png', 'text/plain;charset=utf-8', 'UTF8_STRING', 'text/plain']
            .find(m => mimes.includes(m));
        if (!mime) {
            next();
            return;
        }
        let called = false;
        const proceed = () => {
            if (called || !this._pill)
                return;
            called = true;
            next();
        };
        clipboard.get_content(type, mime, (_clipboard, bytes) => {
            if (!called && bytes?.get_size() > 0) {
                // Copy now: the shell frees these bytes after this callback.
                const data = bytes.toArray().slice();
                this._restoreClipboard = mime.startsWith('image/')
                    ? () => clipboard.set_content(type, mime, new GLib.Bytes(data))
                    : () => clipboard.set_text(type, new TextDecoder().decode(data));
            }
            proceed();
        });
        this._later(500, proceed);  // the app that owns the clipboard may not answer
    }

    // --- timers ---------------------------------------------------------

    _every(ms, callback) {
        const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            if (callback())
                return GLib.SOURCE_CONTINUE;
            this._timers.delete(id);
            return GLib.SOURCE_REMOVE;
        });
        this._timers.add(id);
    }

    _later(ms, callback) {
        this._every(ms, () => {
            callback();
            return false;
        });
    }
}
