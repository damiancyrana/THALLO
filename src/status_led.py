"""Bi-colour status indicator (red + green) driven by a background timer.

The light must keep animating while the main loop is busy: a measurement cycle
blocks for tens of seconds, and an indicator frozen mid-blink is
indistinguishable from a hung controller. A periodic timer owns the animation,
so the pattern survives whatever the foreground code is doing.

Patterns are 8-bit masks, one bit per tick, shifted out LSB first. At the
default 125 ms tick a full cycle takes one second. Masks are plain integers so
the timer callback allocates nothing — it only shifts, masks and writes pins.
"""

from machine import Pin, Timer

import config

# (red_mask, green_mask)
OFF: tuple = (0b00000000, 0b00000000)
OK: tuple = (0b00000000, 0b11111111)  # steady green - running, all well
BUSY: tuple = (0b00000000, 0b00001111)  # blinking green - starting up
WATERING: tuple = (0b00000000, 0b00110011)  # fast green - main pump running
MIXING: tuple = (0b00110011, 0b00110011)  # fast amber - mixer pump running
ARMING: tuple = (0b00001111, 0b00001111)  # slow amber - button held, counting
MANUAL: tuple = (0b00000000, 0b01010101)  # rapid green - manual run in progress
WARN: tuple = (0b11111111, 0b11111111)  # steady amber - needs attention
ERROR: tuple = (0b11111111, 0b00000000)  # steady red - fault, still running
FAULT: tuple = (0b00110011, 0b00000000)  # fast red - critical

_NAMES: dict = {
    OFF: "off",
    OK: "ok",
    BUSY: "busy",
    WATERING: "watering",
    MIXING: "mixing",
    ARMING: "arming",
    MANUAL: "manual",
    WARN: "warn",
    ERROR: "error",
    FAULT: "fault",
}


class StatusLed:
    """Two LEDs on separate pins, animated by a periodic timer.

    Lighting both at once reads as amber, which gives a third state without a
    third pin.
    """

    def __init__(
        self,
        red_pin: int = config.PIN_LED_RED,
        green_pin: int = config.PIN_LED_GREEN,
        active_high: bool = config.LED_ACTIVE_HIGH,
        tick_ms: int = config.LED_TICK_MS,
    ) -> None:
        self._on = 1 if active_high else 0
        self._off = 0 if active_high else 1
        self._red = Pin(red_pin, Pin.OUT, value=self._off)
        self._green = Pin(green_pin, Pin.OUT, value=self._off)

        self._red_mask = 0
        self._green_mask = 0
        self._phase = 0
        self._pattern = OFF

        self._timer = Timer()
        self._timer.init(
            period=tick_ms, mode=Timer.PERIODIC, callback=self._tick
        )

    def set(self, pattern: tuple) -> None:
        """Switch to a pattern, restarting it from its first tick.

        Restarting matters: a state change should be visible immediately, not
        after the previous pattern happens to wrap around.
        """
        if pattern == self._pattern:
            return
        self._pattern = pattern
        self._red_mask, self._green_mask = pattern
        self._phase = 0
        # Paint the first tick now so the change is instant rather than waiting
        # up to one tick for the timer.
        self._red.value(self._on if self._red_mask & 1 else self._off)
        self._green.value(self._on if self._green_mask & 1 else self._off)

    @property
    def state(self) -> str:
        """Human-readable name of the current pattern, for logs."""
        return _NAMES.get(self._pattern, "custom")

    def off(self) -> None:
        """Both LEDs dark."""
        self.set(OFF)

    def deinit(self) -> None:
        """Stop the timer and leave both LEDs dark."""
        try:
            self._timer.deinit()
        except Exception:
            pass
        self._red.value(self._off)
        self._green.value(self._off)

    def _tick(self, _timer) -> None:
        """Timer callback — allocation-free by design."""
        phase = self._phase
        self._phase = (phase + 1) & 7
        self._red.value(self._on if (self._red_mask >> phase) & 1 else self._off)
        self._green.value(
            self._on if (self._green_mask >> phase) & 1 else self._off
        )
