import Gio from 'gi://Gio';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';

const DBUS_SCHEMA = `
<node>
    <interface name="org.qwen_dictate.WindowControl">
        <method name="GetFocusedWindow">
            <arg type="s" direction="out" name="window" />
        </method>
        <method name="ActivateWindow">
            <arg type="u" direction="in" name="id" />
            <arg type="b" direction="out" name="ok" />
        </method>
    </interface>
</node>`;

const OBJECT_PATH = '/org/gnome/shell/extensions/QwenDictate';

export default class QwenDictateWindowHelper extends Extension {
  _windowInfo(win) {
    let wmClass = '';
    let appId = '';
    try {
      wmClass = win.get_wm_class() || '';
    } catch {
      wmClass = '';
    }
    try {
      appId = win.get_gtk_application_id() || '';
    } catch {
      appId = '';
    }
    if (!appId) {
      try {
        appId = win.get_sandboxed_app_id() || '';
      } catch {
        appId = '';
      }
    }
    if (!appId) appId = wmClass;
    let pid = null;
    try {
      pid = win.get_pid();
    } catch {
      pid = null;
    }
    let title = '';
    try {
      title = win.get_title() || '';
    } catch {
      title = '';
    }
    return {
      id: win.get_id(),
      app: appId || wmClass,
      app_id: appId,
      wm_class: wmClass,
      pid,
      title,
    };
  }

  GetFocusedWindow() {
    const win = global.display.focus_window;
    if (!win) return 'null';
    return JSON.stringify(this._windowInfo(win));
  }

  ActivateWindow(id) {
    for (const actor of global.get_window_actors()) {
      const win = actor.meta_window;
      if (!win || win.get_id() !== id) continue;
      if (win.minimized) win.unminimize();
      Main.activateWindow(win);
      return true;
    }
    return false;
  }

  enable() {
    this._dbus = Gio.DBusExportedObject.wrapJSObject(DBUS_SCHEMA, this);
    this._dbus.export(Gio.DBus.session, OBJECT_PATH);
  }

  disable() {
    if (this._dbus) {
      this._dbus.flush();
      this._dbus.unexport();
      this._dbus = null;
    }
  }
}
