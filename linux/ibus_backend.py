"""IBus backend for IBusCommitter: hand text to the system input method.

The daemon registers its own IBus engine once at startup. To deliver text it
switches the global engine to that engine, waits until IBus gives the engine
an input focus (the text box the system considers focused), commits the text,
and switches back. Nothing here guesses where the text box is.

The daemon has no GLib main loop of its own, so this module runs one in a
background thread. IBus calls the engine (enable, focus_in) on that thread;
the delivery thread waits on threading.Event objects.

Interface used by ibus_commit.IBusCommitter:
  available() current_engine() switch(name) wait_focus(timeout) commit(text) restore(name)
"""
import os
import threading
import time

ENGINE_NAME = "whispertyper"
CONTENT_TYPE_GRACE = 0.15  # seconds to wait for the text box's purpose after focus
# Written whenever the user's own engine is observed, read by the systemd
# ExecStopPost line: ibus-daemon clears the global engine when this process
# disconnects, so the previous engine has to be re-applied after we exit.
STATE_FILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "voicetyper-ibus-engine")


class GIBackend:
    def __init__(self, engine_name=ENGINE_NAME, log=print):
        self.engine_name = engine_name
        self.log = log
        self._engine = None
        self._focused = threading.Event()
        self._purpose = None  # IBus.InputPurpose of the focused text box
        self._typed = threading.Event()  # content type received since the last switch
        self._registered = False
        self._bus = None
        self._lock = threading.Lock()
        try:
            self._setup()
        except Exception as e:  # IBus missing or not running: deliver() falls back
            self.log("ibus setup failed", type(e).__name__, e)

    # ---- setup (runs once) ----
    def _setup(self):
        import gi
        gi.require_version("IBus", "1.0")
        from gi.repository import GLib, GObject, IBus
        self._GLib, self._IBus = GLib, IBus
        backend = self

        class WhisperTyperEngine(IBus.Engine):
            __gtype_name__ = "WhisperTyperEngine"

            def do_enable(self):
                backend._engine = self

            def do_disable(self):
                if backend._engine is self:
                    backend._focused.clear()

            def do_focus_in(self):
                backend._engine = self
                backend._focused.set()

            def do_set_content_type(self, purpose, hints):
                # The text box tells the input method what it is for.
                backend._purpose = purpose
                backend._typed.set()

            def do_focus_out(self):
                if backend._engine is self:
                    backend._focused.clear()

        bus = IBus.Bus()
        if not bus.is_connected():
            raise RuntimeError("ibus-daemon not connected")
        bus.connect("disconnected", self._on_disconnected)
        component = IBus.Component(
            name="org.whispertyper.VoiceTyper", description="WhisperTyper voice input",
            version="2", license="MIT", author="WhisperTyper",
            homepage="", command_line="", textdomain="")
        component.add_engine(IBus.EngineDesc(
            name=self.engine_name, longname="WhisperTyper 語音輸入",
            description="Commits dictated text into the focused text box",
            language="zh", license="MIT", author="WhisperTyper",
            icon="audio-input-microphone", layout="default"))
        self._factory = IBus.Factory.new(bus.get_connection())
        self._factory.add_engine(self.engine_name, GObject.type_from_name("WhisperTyperEngine"))
        bus.register_component(component)
        self._bus = bus
        self._registered = True
        self._loop = GLib.MainLoop()
        threading.Thread(target=self._loop.run, name="ibus-loop", daemon=True).start()
        self.log("ibus engine registered", self.engine_name)

    def _on_disconnected(self, bus):
        self._registered = False
        self._focused.clear()
        self.log("ibus disconnected; delivery falls back to paste until the daemon restarts")

    def _on_loop(self, fn):
        """Run fn on the GLib thread and wait for it (bounded)."""
        done = threading.Event()
        box = {}

        def call():
            try:
                box["value"] = fn()
            except Exception as e:
                box["error"] = e
            done.set()
            return False

        self._GLib.idle_add(call)
        if not done.wait(2.0):
            raise TimeoutError("ibus loop did not run the call")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    # ---- backend interface ----
    def available(self):
        return self._registered and self._bus is not None and self._bus.is_connected()

    def current_engine(self):
        desc = self._bus.get_global_engine()
        name = desc.get_name() if desc else None
        if name and name != self.engine_name:
            remember_engine(name)
        return name

    def switch(self, name):
        self._focused.clear()
        self._typed.clear()
        self._purpose = None

        def done(bus, res, _):
            try:
                bus.set_global_engine_async_finish(res)
            except Exception as e:
                self.log("ibus switch failed", e)

        # async on the loop thread: IBus calls back into our factory while switching
        self._on_loop(lambda: self._bus.set_global_engine_async(name, -1, None, done, None))

    def wait_focus(self, timeout):
        if not self._focused.wait(timeout):
            return False
        # The content type (password or not) arrives tens of ms AFTER focus_in
        # (2026-12-05, Brave). Wait for it so is_secure() is meaningful; apps
        # that never send one are treated as ordinary text boxes.
        self._typed.wait(CONTENT_TYPE_GRACE)
        return True

    def is_secure(self):
        P = self._IBus.InputPurpose
        return self._purpose in (P.PASSWORD, P.PIN)

    def commit(self, text):
        def do():
            if self._engine is None:
                raise RuntimeError("engine instance missing")
            self._engine.commit_text(self._IBus.Text.new_from_string(text))
        self._on_loop(do)
        time.sleep(0.05)  # let the commit reach the app before the engine goes away

    def restore(self, name):
        self._bus.set_global_engine(name)


def remember_engine(name):
    try:
        with open(STATE_FILE, "w") as f:
            f.write(name)
    except OSError:
        pass
