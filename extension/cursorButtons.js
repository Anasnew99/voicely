// Small buttons just above the text cursor of the focused text field: one to
// dictate, and one to rewrite selected text or the last dictation.
//
// GNOME Shell is the input method for every app, so apps tell it when a text
// field gains focus, what kind of field it is, where the cursor is and whether
// text is selected. That is all this uses: it never looks at the text.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import IBus from 'gi://IBus';
import Meta from 'gi://Meta';
import St from 'gi://St';

import * as IBusManager from 'resource:///org/gnome/shell/misc/ibusManager.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const SIZE = 26;
const SPACING = 4;
const GAP = 18;                 // to the side of the text cursor
const LIFT = 4;                 // above the cursor's line, so the text stays readable
const AFTER_FOCUS_MS = 250;     // focus arrives as a burst of events
const AFTER_TYPING_MS = 2000;   // come back once the user pauses
const SETTLE_MS = 400;           // cursor moves this soon after focus aren't typing
const CLICK_DISTANCE = 40;
const FADE_MS = 120;
const PASTE_MS = 1000;           // the cursor moves this soon after a paste
const NO_CURSOR_MS = 8000;      // how long to offer a rewrite with no cursor to follow

const SECRET_PURPOSES = [IBus.InputPurpose.PASSWORD, IBus.InputPurpose.PIN];

function newButton(name, icon, onClick) {
    const button = new St.Button({
        style_class: 'voicely-button', width: SIZE, height: SIZE,
        can_focus: false, track_hover: true, accessible_name: name,
        child: new St.Icon({icon_name: icon, icon_size: 14}),
    });
    button.connect('clicked', onClick);
    return button;
}

export class CursorButtons {
    // isAllowed(window) can rule windows out. getOffers(reply) calls back with
    // whether dictation and rewriting are on. onRewrite(typed) gets true for the text that was
    // just dictated, and false for a selection.
    constructor({isAllowed, getOffers, onDictate, onRewrite}) {
        this._isAllowed = isAllowed;
        this._getOffers = getOffers;
        this._on = null;        // what is on: {dictation, rewriting}, once known
        this._wanted = false;   // the buttons should be showing
        this._offer = null;     // what the rewrite button is for, if anything
        this._selected = false; // the app says that text is selected
        this._pastedAt = -PASTE_MS * 1000;
        this._enabled = true;
        this._focused = false;
        this._secret = false;
        this._cursor = null;
        this._focusedAt = 0;
        this._pinned = false;
        this._timer = 0;
        this._pointer = [0, 0];

        this.mic = newButton('Dictate with Voicely', 'audio-input-microphone-symbolic', onDictate);
        this.rewrite = newButton('Rewrite with Voicely', 'document-edit-symbolic',
            () => this._offer && onRewrite(this._offer.typed));
        this.actor = new St.BoxLayout({
            style: `spacing: ${SPACING}px;`, visible: false, opacity: 0});
        this.actor.add_child(this.mic);
        this.actor.add_child(this.rewrite);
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
                this._selected = false;
                this._offer = null;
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
            this._cursorMoved(rect.origin.x, rect.origin.y, rect.size.height),
        'surrounding-text-set', () => this._selectionReported(), this);
        // Not every app reports its selection, but nearly all fill the clipboard
        // that the middle mouse button pastes.
        global.display.get_selection().connectObject('owner-changed', (_selection, type, source) => {
            if (type !== Meta.SelectionType.SELECTION_PRIMARY)
                return;
            if (source && this._focused)
                this._offerSelection();
            else if (!source && !this._offer?.typed)
                this.withdraw();
        }, this);
        global.display.connectObject(
            'notify::focus-window', () => {
                this._offer = null;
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
        global.display.get_selection().disconnectObject(this);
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

    // While dictating, the microphone stays put and shows that it is on.
    setListening(on) {
        if (on) {
            this.withdraw();
            this._pinned = true;
            this.mic.add_style_class_name('on');
        } else {
            this._pinned = false;
            this.mic.remove_style_class_name('on');
            this._hide();
        }
    }

    // Show the buttons again after a dictation has finished.
    offer() {
        if (!this.actor.visible)
            this._showAfter(AFTER_TYPING_MS);
    }

    // Voicely has pasted text. A dictation can then be rewritten.
    pasted(dictation) {
        this._pastedAt = GLib.get_monotonic_time();
        this._selected = false;
        this.withdraw();
        if (dictation)
            this._offerRewrite(true, PASTE_MS);
    }

    _offerSelection() {
        // Pasting over a selection makes apps announce one that isn't there.
        if (GLib.get_monotonic_time() - this._pastedAt > PASTE_MS * 1000)
            this._offerRewrite(false, SETTLE_MS);
    }

    // The cursor may still move for `wait` ms because of the text itself.
    _offerRewrite(typed, wait) {
        this._offer = {typed, until: GLib.get_monotonic_time() + wait * 1000};
        this._showAfter(AFTER_FOCUS_MS);
    }

    // Hide while busy. A selection is offered again if it is still there.
    hide() {
        if (this._offer?.typed)
            this._offer = null;
        this._hide();
    }

    withdraw() {
        this._offer = null;
        this.rewrite.hide();
        if (this.actor.visible && !this.mic.visible)
            this._hide();
    }

    _selectionReported() {
        const [text, cursor, anchor] = Main.inputMethod.getSurroundingText();
        const selected = text !== null && cursor !== anchor;
        // Some apps always send the same number twice, so only a change counts.
        if (selected === this._selected)
            return;
        this._selected = selected;
        if (selected)
            this._offerSelection();
        else if (!this._offer?.typed)
            this.withdraw();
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
        // Moving on means the text isn't wanted, unless the move came with it.
        const offered = this._offer &&
            (this._selected || GLib.get_monotonic_time() < this._offer.until);
        if (!offered)
            this._offer = null;
        if (!last || settling || clicked || offered) {
            this._showAfter(AFTER_FOCUS_MS);
        } else {
            this._hide();
            this._showAfter(AFTER_TYPING_MS);
        }
    }

    _showAfter(ms) {
        this._after(ms, () => this._show());
    }

    _after(ms, callback) {
        this._clearTimer();
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._timer = 0;
            callback();
            return GLib.SOURCE_REMOVE;
        });
    }

    _clearTimer() {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
    }

    // Ask each time, as the settings may have changed since.
    _refresh() {
        this._getOffers((dictation, rewriting) => {
            const last = this._on;
            this._on = {dictation, rewriting};
            if (this._wanted && (dictation !== last?.dictation || rewriting !== last?.rewriting))
                this._show(false);
        });
    }

    _show(refresh = true) {
        const window = global.display.focus_window;
        if (this._pinned || (this._focused && this._secret) || !window ||
            Main.overview.visible || Main.modalCount > 0 || !this._isAllowed(window))
            return;
        if (global.get_pointer()[2] & Clutter.ModifierType.BUTTON1_MASK) {
            this._showAfter(AFTER_FOCUS_MS);  // still selecting
            return;
        }
        this._wanted = true;
        if (refresh)
            this._refresh();
        if (!this._on)
            return;  // the answer brings us back here
        const offer = this._on.rewriting ? this._offer : null;
        const mic = this._enabled && this._on.dictation;
        const spot = this._findSpot(window, mic && offer ? SIZE * 2 + SPACING : SIZE);
        this.mic.visible = mic && spot !== null;
        this.rewrite.visible = offer !== null && (spot !== null || offer.typed);
        if (!this.mic.visible && !this.rewrite.visible) {
            this._hide();
            return;
        }
        if (spot) {
            this.actor.set_position(...spot);
        } else {
            // This app doesn't say where its cursor is: use the pill's place.
            const area = Main.layoutManager.getWorkAreaForMonitor(window.get_monitor());
            this.actor.set_position(Math.round(area.x + (area.width - SIZE) / 2),
                area.y + area.height - SIZE - 28);
            this._after(NO_CURSOR_MS, () => {
                this.withdraw();
                this._hide();
            });
        }
        this.actor.show();
        this.actor.ease({opacity: 255, duration: FADE_MS});
    }

    // Where the buttons go, or null if the cursor's position isn't known.
    _findSpot(window, width) {
        if (!this._focused || !this._cursor)
            return null;
        const frame = window.get_frame_rect();
        const {x, y, height} = this._cursor;
        // A position outside the window is left over from another field.
        if (x < frame.x || x > frame.x + frame.width ||
            y < frame.y || y > frame.y + frame.height)
            return null;
        let left = x + GAP;
        if (left + width > frame.x + frame.width)
            left = x - GAP - width;
        let top = y - LIFT - SIZE;
        if (top < frame.y)  // no room above: go below the line instead
            top = y + height + LIFT;
        return [Math.round(left), Math.round(top)];
    }

    _hide() {
        if (this._pinned)
            return;
        this._wanted = false;
        this._clearTimer();
        this.actor.remove_all_transitions();
        this.actor.opacity = 0;
        this.actor.hide();
    }
}
