// A small microphone button just above the text cursor of the focused text field.
//
// GNOME Shell is the input method for every app, so apps tell it when a text
// field gains focus, what kind of field it is and where the cursor is. That is
// all this uses: it never sees the text.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import IBus from 'gi://IBus';
import St from 'gi://St';

import * as IBusManager from 'resource:///org/gnome/shell/misc/ibusManager.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const SIZE = 26;
const GAP = 18;                 // to the side of the text cursor
const LIFT = 4;                 // above the cursor's line, so the text stays readable
const AFTER_FOCUS_MS = 250;     // focus arrives as a burst of events
const AFTER_TYPING_MS = 2000;   // come back once the user pauses
const SETTLE_MS = 400;           // cursor moves this soon after focus aren't typing
const CLICK_DISTANCE = 40;
const FADE_MS = 120;

const SECRET_PURPOSES = [IBus.InputPurpose.PASSWORD, IBus.InputPurpose.PIN];

export class MicButton {
    // isAllowed(window) can rule windows out; onClick runs when it is pressed.
    constructor({isAllowed, onClick}) {
        this._isAllowed = isAllowed;
        this._enabled = true;
        this._focused = false;
        this._secret = false;
        this._cursor = null;
        this._focusedAt = 0;
        this._pinned = false;
        this._timer = 0;
        this._pointer = [0, 0];

        this.actor = new St.Button({
            style_class: 'voicely-mic', width: SIZE, height: SIZE,
            can_focus: false, track_hover: true, visible: false, opacity: 0,
            accessible_name: 'Dictate with Voicely',
            child: new St.Icon({icon_name: 'audio-input-microphone-symbolic', icon_size: 14}),
        });
        this.actor.connect('clicked', onClick);
        Main.layoutManager.addTopChrome(this.actor);
        this.actor.hide();

        this._ibus = IBusManager.getIBusManager();
        this._ibus.connectObject(
            'focus-in', () => {
                this._focused = true;
                this._focusedAt = GLib.get_monotonic_time();
                this._showAfter(AFTER_FOCUS_MS);
            },
            'focus-out', () => {
                this._focused = false;
                this._cursor = null;
                this._hide();
            },
            'set-content-type', (_ibus, purpose, hints) => {
                this._secret = SECRET_PURPOSES.includes(purpose) ||
                    (hints & IBus.InputHints.HIDDEN_TEXT) !== 0;
                if (this._secret)
                    this._hide();
            },
            // Repeats the position after focus-in, when the signal below may have
            // come too early. For XWayland apps it is the only source.
            'set-cursor-location', (_ibus, rect) =>
                this._cursorMoved(rect.x, rect.y, rect.height), this);
        Main.inputMethod.connectObject('cursor-location-changed', (_im, rect) =>
            this._cursorMoved(rect.origin.x, rect.origin.y, rect.size.height), this);
        global.display.connectObject(
            'notify::focus-window', () => {
                this._hide();
                this._showAfter(AFTER_FOCUS_MS);
            },
            'grab-op-begin', () => this._hide(), this);
        Main.overview.connectObject('showing', () => this._hide(), this);
    }

    destroy() {
        this._clearTimer();
        this._ibus.disconnectObject(this);
        Main.inputMethod.disconnectObject(this);
        global.display.disconnectObject(this);
        Main.overview.disconnectObject(this);
        this.actor.destroy();
    }

    // Keeps following focus while off, so turning it on works at once.
    setEnabled(on) {
        this._enabled = on;
        if (on)
            this._showAfter(AFTER_FOCUS_MS);
        else if (!this._pinned)
            this._hide();
    }

    // While dictating, the button stays put and shows that it is on.
    setListening(on) {
        this._pinned = on;
        if (on)
            this.actor.add_style_class_name('on');
        else
            this.actor.remove_style_class_name('on');
        if (!on)
            this._hide();
    }

    // Offer the button again after a dictation has finished.
    offer() {
        this._showAfter(AFTER_TYPING_MS);
    }

    _cursorMoved(...position) {
        // The two sources round differently; compare whole pixels.
        const [x, y, height] = position.map(Math.trunc);
        // Apps send empty or broken positions while focus is changing.
        if (![x, y, height].every(Number.isFinite) || (x === 0 && y === 0))
            return;
        const last = this._cursor;
        if (last && last.x === x && last.y === y && last.height === height)
            return;
        this._cursor = {x, y, height};
        if (this._pinned)
            return;
        // A click puts the cursor next to a pointer that has just moved.
        const [px, py] = global.get_pointer();
        const pointerMoved = px !== this._pointer[0] || py !== this._pointer[1];
        const settling = GLib.get_monotonic_time() - this._focusedAt < SETTLE_MS * 1000;
        const clicked = pointerMoved && Math.hypot(px - x, py - y) < CLICK_DISTANCE;
        this._pointer = [px, py];
        if (!last || settling || clicked) {
            this._showAfter(AFTER_FOCUS_MS);
        } else {
            this._hide();
            this._showAfter(AFTER_TYPING_MS);
        }
    }

    _showAfter(ms) {
        this._clearTimer();
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._timer = 0;
            this._show();
            return GLib.SOURCE_REMOVE;
        });
    }

    _clearTimer() {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
    }

    _show() {
        const window = global.display.focus_window;
        if (!this._enabled || this._pinned || !this._focused || this._secret || !this._cursor || !window ||
            Main.overview.visible || Main.modalCount > 0 || !this._isAllowed(window))
            return;
        const frame = window.get_frame_rect();
        const {x, y, height} = this._cursor;
        // A position outside the window is left over from another field.
        if (x < frame.x || x > frame.x + frame.width ||
            y < frame.y || y > frame.y + frame.height)
            return;
        let left = x + GAP;
        if (left + SIZE > frame.x + frame.width)
            left = x - GAP - SIZE;
        let top = y - LIFT - SIZE;
        if (top < frame.y)  // no room above: go below the line instead
            top = y + height + LIFT;
        this.actor.set_position(Math.round(left), Math.round(top));
        this.actor.show();
        this.actor.ease({opacity: 255, duration: FADE_MS});
    }

    _hide() {
        if (this._pinned)
            return;
        this._clearTimer();
        this.actor.remove_all_transitions();
        this.actor.opacity = 0;
        this.actor.hide();
    }
}
