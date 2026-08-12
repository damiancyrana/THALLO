"""Pump control through the relay board.

Two pumps hang off the controller:

  * the main pump  — pushes water from the tank out to the plants,
  * the mixer pump — circulates the liquid inside the tank so the nutrient
    solution stays blended and does not settle into layers.

Signal path per channel (from the schematic):

    GPxx --[R 4.7k]-- base of BC547, R 10k base-to-ground
                      collector -> relay board IN (pulled to +5 V by 10k)

The transistor inverts: a HIGH on the GPIO turns it on, which drags IN down to
ground and energises the relay. So HIGH = pumping, regardless of the fact that
the relay board itself is triggered by a low level.

Every pump enforces its own hard time limit through a one-shot timer that
fires independently of the main loop. Water is the one thing here that cannot
be un-spilled, so the cut-off must not depend on foreground code still running.
"""

import time

from machine import Pin, Timer

import config


class Pump:
    """A single pump behind one relay channel.

    Safety is layered, because any one layer can fail:

    1. the pin starts as an input with a pull-down, so the reset window cannot
       kick the relay before the code takes over,
    2. `on()` refuses to act unless `arm()` opened a window just before it,
    3. a one-shot timer force-stops the pump in the background,
    4. `assert_on()` re-writes the pin periodically, in case a coil transient
       disturbed it.
    """

    def __init__(
        self,
        pin: int,
        name: str,
        max_run_s: int,
        active_high: bool = config.PUMP_ACTIVE_HIGH,
    ) -> None:
        self.name = name
        self.max_run_s = max_run_s
        self._on_level = 1 if active_high else 0
        self._off_level = 0 if active_high else 1

        # Settle the line low before claiming it as an output: during reset the
        # pin is high-impedance and only the external resistor holds the base
        # down. Driving it straight to output risks a glitch on the relay.
        Pin(pin, Pin.IN, Pin.PULL_DOWN)
        time.sleep_ms(5)
        self._pin = Pin(pin, Pin.OUT, value=self._off_level)
        try:
            self._pin.drive(3)  # strongest drive - harder to disturb
        except Exception:
            pass  # not available on every port

        self._running = False
        self._armed_until_ms = 0
        self._started_ms = 0
        self._kill_timer = None
        # Limit in force for the current run. Manual runs raise it; it never
        # becomes unlimited, because a jammed button must still time out.
        self._active_limit = max_run_s

    # --- state ---

    @property
    def running(self) -> bool:
        return self._running

    def elapsed_s(self) -> float:
        """Seconds since the pump started, 0.0 when stopped."""
        if not self._running:
            return 0.0
        return time.ticks_diff(time.ticks_ms(), self._started_ms) / 1000.0

    def remaining_s(self) -> float:
        """Seconds left before the hard cut-off, 0.0 when stopped."""
        if not self._running:
            return 0.0
        return max(0.0, self._active_limit - self.elapsed_s())

    @property
    def limit_s(self) -> int:
        """Cut-off in force for the current (or next) run."""
        return self._active_limit

    @property
    def pin_level(self) -> int:
        """Actual level on the control pin — what the transistor really sees."""
        return self._pin.value()

    # --- control ---

    def arm(self, window_s: int = 5) -> None:
        """Open a short window during which `on()` is allowed.

        Without this, a stray `on()` from anywhere in the codebase does
        nothing — starting a pump has to be deliberate.
        """
        self._armed_until_ms = time.ticks_add(time.ticks_ms(), window_s * 1000)

    def on(self, force: bool = False, max_run_s: int = None) -> bool:
        """Start the pump. Returns False when refused because it was not armed.

        Args:
            force: bypass the arming window (use sparingly).
            max_run_s: override the cut-off for this run only — manual runs need
                longer than a scheduled cycle. There is no way to disable it.
        """
        if not force and time.ticks_diff(self._armed_until_ms, time.ticks_ms()) <= 0:
            print("[pump:{}] refused - not armed".format(self.name))
            return False

        self._active_limit = self.max_run_s if max_run_s is None else max_run_s
        self._pin.value(self._on_level)
        self._running = True
        self._started_ms = time.ticks_ms()
        self._armed_until_ms = 0  # one-shot: arming is consumed
        self._arm_hard_kill()
        print("[pump:{}] ON (limit {}s)".format(self.name, self._active_limit))
        return True

    def off(self) -> None:
        """Stop the pump and cancel the hard cut-off."""
        self._pin.value(self._off_level)
        was_running = self._running
        self._running = False
        self._armed_until_ms = 0
        self._cancel_hard_kill()
        if was_running:
            print("[pump:{}] OFF".format(self.name))

    def assert_on(self) -> None:
        """Re-write the pin while running, to shrug off electrical noise."""
        if self._running:
            self._pin.value(self._on_level)

    def run_for(self, seconds: float, tick: float = 0.2) -> float:
        """Run for `seconds`, blocking, never longer than `max_run_s`.

        Returns how long the pump actually ran. The hard-kill timer stays armed
        throughout, so even a hang inside this loop cannot leave it pumping.
        """
        limit = min(seconds, self.max_run_s)
        self.arm()
        if not self.on():
            return 0.0

        deadline = time.ticks_add(time.ticks_ms(), int(limit * 1000))
        try:
            while time.ticks_diff(deadline, time.ticks_ms()) > 0:
                self.assert_on()
                time.sleep(tick)
        finally:
            ran = self.elapsed_s()
            self.off()
        return ran

    # --- hard cut-off, independent of the main loop ---

    def _arm_hard_kill(self) -> None:
        try:
            if self._kill_timer is None:
                self._kill_timer = Timer()
            self._kill_timer.init(
                period=max(1, int(self._active_limit * 1000)),
                mode=Timer.ONE_SHOT,
                callback=self._hard_kill,
            )
        except Exception as exc:
            # A pump that cannot arm its own cut-off must not run at all.
            print("[pump:{}] hard-kill arm FAILED:".format(self.name), exc)
            self._pin.value(self._off_level)
            self._running = False

    def _cancel_hard_kill(self) -> None:
        try:
            if self._kill_timer is not None:
                self._kill_timer.deinit()
        except Exception:
            pass

    def _hard_kill(self, _timer) -> None:
        """Timer callback: drop the pin first, ask questions later.

        Writing the pin allocates nothing, so it is safe here whatever the
        interpreter is doing.
        """
        self._pin.value(self._off_level)
        self._running = False


def build_pumps() -> tuple:
    """Create both pumps in their safe, stopped state.

    Returns:
        (main, mixer) — main irrigation pump and tank mixer pump.
    """
    main = Pump(
        config.PIN_PUMP_MAIN,
        "main",
        config.PUMP_MAIN_MAX_RUN_S,
    )
    mixer = Pump(
        config.PIN_PUMP_MIXER,
        "mixer",
        config.PUMP_MIXER_MAX_RUN_S,
    )
    return main, mixer
