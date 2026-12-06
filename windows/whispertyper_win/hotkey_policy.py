"""Right Alt tap detection (pure logic, no Win32)."""
from dataclasses import dataclass
from typing import Optional

VK_RMENU = 0xA5
VK_LCONTROL = 0xA2
VK_ESCAPE = 0x1B


@dataclass(frozen=True)
class Decision:
    action: Optional[str] = None
    suppress: bool = False
    send_mask: bool = False


class RightAltPolicy:
    def __init__(self):
        self._ralt_down = False
        self._tainted = False
        self._esc_swallowed = False

    def on_key(self, vk, down, injected, recording):
        if injected:
            return Decision()
        if self._ralt_down and vk not in (VK_RMENU, VK_LCONTROL):
            self._tainted = True
        if vk == VK_ESCAPE:
            if down and recording:
                self._esc_swallowed = True
                return Decision(action="cancel", suppress=True)
            if down:
                self._esc_swallowed = False
            if self._esc_swallowed:
                if not down:
                    self._esc_swallowed = False
                return Decision(suppress=True)
            return Decision()
        if vk == VK_RMENU:
            if down:
                if not self._ralt_down:
                    self._tainted = False
                self._ralt_down = True
            else:
                was_tap = self._ralt_down and not self._tainted
                self._ralt_down = False
                self._tainted = False
                if was_tap:
                    return Decision(action="toggle", send_mask=True)
        return Decision()
