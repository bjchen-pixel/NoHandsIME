// WhisperTyper Focus: ask the desktop, not the apps, which window has keyboard focus.
// D-Bus: org.whispertyper.Focus /org/whispertyper/Focus org.whispertyper.Focus.Get() -> JSON string
// Returns only pid and WM class. Window titles are deliberately not exposed.
import Gio from 'gi://Gio';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IFACE = `<node>
  <interface name="org.whispertyper.Focus">
    <method name="Get"><arg type="s" direction="out" name="json"/></method>
  </interface>
</node>`;

export default class WhisperTyperFocus extends Extension {
    enable() {
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, '/org/whispertyper/Focus');
        this._nameId = Gio.bus_own_name_on_connection(
            Gio.DBus.session, 'org.whispertyper.Focus', Gio.BusNameOwnerFlags.NONE, null, null);
    }

    disable() {
        this._dbus?.unexport();
        this._dbus = null;
        if (this._nameId) Gio.bus_unown_name(this._nameId);
        this._nameId = 0;
    }

    Get() {
        const win = global.display.get_focus_window();
        if (!win)
            return JSON.stringify({ok: false});
        return JSON.stringify({
            ok: true,
            pid: win.get_pid(),
            wm_class: win.get_wm_class() || '',
        });
    }
}
