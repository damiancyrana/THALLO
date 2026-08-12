"""System state presentation — display and status LED, kept in one place.

Everything that reports system state goes through here. Driving the panel from
one call site and the LED from another is how they end up contradicting each
other: the screen reading "idle" while the light blinks "watering".

State is *derived from the hardware*, not pushed in. `refresh()` asks the pumps
what they are actually doing rather than waiting to be told. That matters
because a pump can also be stopped by its hard-kill timer, which fires in an
interrupt where touching I2C is forbidden — polling sidesteps the problem
instead of working around it.

Screen texts are Polish without diacritics, because the built-in 8x8 font has
no glyphs for them. At 128 px wide that is 16 characters per row, 3 rows.
"""

import time

import config
import status_led

# Internal state names. Not user-visible - the screen texts live in _render().
_READY: str = "ready"
_WATERING: str = "watering"
_MIXING: str = "mixing"
_BOTH: str = "both"
_ARMING: str = "arming"
_MANUAL: str = "manual"
_ERROR: str = "error"


class Ui:
    """Single owner of the display and the status LED."""

    def __init__(
        self,
        display,
        led,
        name: str = config.SYSTEM_NAME,
        subtitle: str = config.SYSTEM_SUBTITLE,
        version: str = config.SYSTEM_VERSION,
    ) -> None:
        self._d = display
        self._led = led
        self._name = name
        self._subtitle = subtitle
        self._version = version

        self._main = None
        self._mixer = None
        self._button = None
        self._error = None  # (title, detail) - sticky until cleared
        # Last rendered (state, seconds). Guards against rebuilding strings and
        # re-pushing frames when nothing has actually changed.
        self._key = None

    def bind_pumps(self, main_pump=None, mixer_pump=None) -> None:
        """Tell the UI which pumps to watch."""
        self._main = main_pump
        self._mixer = mixer_pump

    def bind_button(self, button=None) -> None:
        """Tell the UI which button to watch, for the hold countdown."""
        self._button = button

    # --- explicit screens ---

    def splash(self, hold_s: float = 2.0) -> None:
        """Welcome screen: system name, subtitle, version."""
        self._led.set(status_led.BUSY)
        self._d.center_lines(self._name, self._subtitle, "v" + self._version)
        if hold_s > 0:
            time.sleep(hold_s)
        self._key = None  # force a repaint on the next refresh

    def notice(self, title: str, detail: str = "", hold_s: float = 0.0) -> None:
        """Transient message. Overwritten by the next refresh()."""
        self._d.lines(title, detail)
        if hold_s > 0:
            time.sleep(hold_s)
        self._key = None

    def error(self, title: str, detail: str = "") -> None:
        """Latch an error. Stays on screen until cleared."""
        self._error = (title, detail)
        self._key = None
        self.refresh()

    def clear_error(self) -> None:
        if self._error is not None:
            self._error = None
            self._key = None

    @property
    def has_error(self) -> bool:
        return self._error is not None

    # --- the workhorse ---

    def refresh(self) -> None:
        """Bring screen and LED in line with reality.

        Cheap enough to call from a tight loop: when neither the state nor the
        elapsed second changed, it returns before allocating anything.
        """
        main_on = self._main is not None and self._main.running
        mix_on = self._mixer is not None and self._mixer.running
        btn = self._button

        if self._error is not None:
            state, secs, limit = _ERROR, 0, 0
        elif btn is not None and btn.arming:
            # Held, but not yet long enough — show the countdown so the hold
            # does not feel like nothing is happening.
            state = _ARMING
            secs, limit = int(btn.held_s), int(btn.hold_target_s)
        elif main_on and btn is not None and btn.held:
            # Pump running while the button is held: that is a manual run.
            state = _MANUAL
            secs, limit = int(self._main.elapsed_s()), self._main.limit_s
        elif main_on and mix_on:
            state = _BOTH
            secs, limit = int(self._main.elapsed_s()), self._main.limit_s
        elif main_on:
            state = _WATERING
            secs, limit = int(self._main.elapsed_s()), self._main.limit_s
        elif mix_on:
            state = _MIXING
            secs, limit = int(self._mixer.elapsed_s()), self._mixer.limit_s
        else:
            state, secs, limit = _READY, 0, 0

        key = (state, secs)
        if key == self._key:
            return
        self._key = key
        self._render(state, secs, limit)

    def _render(self, state: str, secs: int, limit: int) -> None:
        if state is _ERROR:
            title, detail = self._error
            self._led.set(status_led.ERROR)
            self._d.lines("BLAD", title, detail)
            return

        if state is _READY:
            self._led.set(status_led.OK)
            self._d.lines(self._name, "GOTOWY", "pompy: stop")
            return

        clock = "{}s / {}s".format(secs, limit)

        if state is _ARMING:
            self._led.set(status_led.ARMING)
            self._d.lines("RECZNE URUCH.", "przytrzymaj", clock)
        elif state is _MANUAL:
            self._led.set(status_led.MANUAL)
            self._d.lines("PRACA RECZNA", "pompa glowna", clock)
        elif state is _WATERING:
            self._led.set(status_led.WATERING)
            self._d.lines("PODLEWANIE", "pompa glowna", clock)
        elif state is _MIXING:
            self._led.set(status_led.MIXING)
            self._d.lines("MIESZANIE", "pompa pomocn.", clock)
        else:  # _BOTH
            self._led.set(status_led.WATERING)
            self._d.lines("PODLEWANIE", "+ mieszanie", clock)
