"""Deliver text through an IBus engine so the system input method places it.

Pure decision logic; no gi import. All IBus specifics go through a
duck-typed backend object:

    available() -> bool            IBus reachable and our engine registered
    current_engine() -> str|None   name of the current global engine
    switch(name) -> None           switch the global engine to `name`
    wait_focus(timeout) -> bool    True once our engine has an input focus
    commit(text) -> None           commit text through our engine
    restore(name) -> None          set the global engine back to `name`
    is_secure() -> bool            focused text box declared a password/PIN
                                   purpose (called only after wait_focus True)

deliver() returns one of: ibus_committed, ibus_unavailable, ibus_no_focus,
ibus_error, ibus_skipped_empty, ibus_secure. It never raises.
"""


class IBusCommitter:
    def __init__(self, backend, engine_name, focus_timeout=0.3):
        self.backend = backend
        self.engine_name = engine_name
        self.focus_timeout = focus_timeout
        self._last_real_engine = None  # last non-own engine seen

    def _focus_is_secure(self):
        try:
            return bool(self.backend.is_secure())
        except Exception:
            return True  # fail closed: never type into a possible password box

    def _user_chose_other_engine(self, prev):
        try:
            now = self.backend.current_engine()
        except Exception:
            return False
        return bool(now) and now not in (self.engine_name, prev)

    def deliver(self, text):
        if not text or not text.strip():
            return "ibus_skipped_empty"
        backend = self.backend
        prev = None
        switched = False
        try:
            if not backend.available():
                return "ibus_unavailable"
            current = backend.current_engine()
            if current and current != self.engine_name:
                self._last_real_engine = current
            prev = self._last_real_engine
            switched = True  # from here on a failure may leave our engine active
            backend.switch(self.engine_name)
            if not backend.wait_focus(self.focus_timeout):
                result = "ibus_no_focus"
            elif self._focus_is_secure():
                result = "ibus_secure"
            else:
                backend.commit(text)
                result = "ibus_committed"
        except Exception:
            result = "ibus_error"
        if switched and prev is not None and not self._user_chose_other_engine(prev):
            try:
                backend.restore(prev)
            except Exception:
                pass  # the earlier outcome is what the caller needs
        return result
