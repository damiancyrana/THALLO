"""Momentary push-button with a hold-to-confirm threshold.

Wiring, as actually built:

    +3V3 --[R12 10k]--+-- [R14 22R] --> GPIO
                      |
                    [C7 20nF]      SW1
                      |             |
                     GND ----------GND

The pin therefore reads HIGH at rest and LOW while pressed.

R12/C7 give a time constant of only ~200 us (10k x 20nF). Mechanical contact
bounce typically lasts 1-10 ms, so this filter does *not* cover it — the
software debounce below is the primary defence against bounce, not a backup.
Hence the deliberately generous window. R14 is there to limit current into the
pin on ESD or a mis-wire, and does not affect timing.

The hold threshold exists so a brush against the button cannot start a pump.
Nothing happens until the contact has been closed continuously for the full
period — releasing early resets the count, it does not accumulate.
"""

import time

from machine import Pin

import config


class HoldButton:
    """Push-button that reports both a press and a sustained hold.

    Poll `update()` from the main loop, then read the properties. Polling keeps
    the button on the same model as everything else here: no interrupt handler
    that could fire while the display is mid-transfer.
    """

    def __init__(
        self,
        pin: int,
        hold_s: float = config.BUTTON_HOLD_S,
        active_low: bool = config.BUTTON_ACTIVE_LOW,
        debounce_ms: int = config.BUTTON_DEBOUNCE_MS,
    ) -> None:
        # The external 10k pull-up already defines the line; the internal one is
        # harmless in parallel and keeps the input defined if the wire falls off.
        pull = Pin.PULL_UP if active_low else Pin.PULL_DOWN
        self._pin = Pin(pin, Pin.IN, pull)
        self._active_low = active_low
        self._hold_ms = int(hold_s * 1000)
        self._debounce_ms = debounce_ms

        self._raw = False  # last raw reading
        self._changed_ms = time.ticks_ms()  # when the raw reading last flipped
        self._stable = False  # debounced state
        self._pressed_ms = 0  # when the stable press began

    def update(self) -> None:
        """Sample the pin. Call this often — it is a few microseconds."""
        raw = self._pin.value()
        pressed_now = (raw == 0) if self._active_low else (raw == 1)
        now = time.ticks_ms()

        if pressed_now != self._raw:
            self._raw = pressed_now
            self._changed_ms = now
            return  # too fresh to trust

        if time.ticks_diff(now, self._changed_ms) < self._debounce_ms:
            return  # still settling

        if pressed_now != self._stable:
            self._stable = pressed_now
            self._pressed_ms = now if pressed_now else 0

    @property
    def pressed(self) -> bool:
        """Debounced contact state."""
        return self._stable

    @property
    def held_s(self) -> float:
        """How long the button has been held, 0.0 when released."""
        if not self._stable:
            return 0.0
        return time.ticks_diff(time.ticks_ms(), self._pressed_ms) / 1000.0

    @property
    def held(self) -> bool:
        """True once the press has lasted past the threshold."""
        if not self._stable:
            return False
        return time.ticks_diff(time.ticks_ms(), self._pressed_ms) >= self._hold_ms

    @property
    def hold_target_s(self) -> float:
        """The threshold, for progress display."""
        return self._hold_ms / 1000.0

    @property
    def arming(self) -> bool:
        """Pressed, but not yet past the threshold."""
        return self._stable and not self.held
