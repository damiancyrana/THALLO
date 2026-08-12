"""THALLO irrigation controller — entry point."""

import time

import config
import pump
from button import HoldButton
from display import Display
from pump import Pump
from status_led import StatusLed
from ui import Ui

# Module-level so the garbage collector never reclaims these objects (and with
# them the LED timer and the pump cut-off timers) once main() returns.
led: StatusLed = None
display: Display = None
ui: Ui = None
main_pump: Pump = None
mixer_pump: Pump = None
button: HoldButton = None

# Manual-run state.
#   _manual_active: this run was started by the button, so releasing stops it.
#   _manual_locked: the safety limit cut a manual run short. Without this the
#                   pump would restart the instant the timer fired while the
#                   button stayed down, looping around the limit forever. The
#                   lock clears only when the button is physically released.
_manual_active: bool = False
_manual_locked: bool = False


_last_logged_press: bool = False
_last_pin_log_ms: int = 0


def _log(msg: str) -> None:
    """Append an event to flash, so the history survives a reset."""
    if not config.BUTTON_DEBUG_LOG:
        return
    try:
        with open(config.BUTTON_LOG_FILE, "a") as f:
            f.write("t={:.1f}s {}\n".format(time.ticks_ms() / 1000.0, msg))
    except Exception as exc:
        print("[log] write failed:", exc)


def handle_manual_button() -> None:
    """Run the main pump for as long as the button is held past its threshold."""
    global _manual_active, _manual_locked, _last_logged_press, _last_pin_log_ms

    button.update()

    # While a manual run is in progress, record what the control pin is really
    # doing. "running" is the controller's belief; pin_level is the truth the
    # transistor sees, and only the second one can explain a silent relay.
    if _manual_active:
        now_ms = time.ticks_ms()
        if time.ticks_diff(now_ms, _last_pin_log_ms) >= 2000:
            _last_pin_log_ms = now_ms
            _log(
                "  praca: GP{}={} running={} elapsed={:.1f}s".format(
                    config.PIN_PUMP_MAIN,
                    main_pump.pin_level,
                    main_pump.running,
                    main_pump.elapsed_s(),
                )
            )

    if button.pressed != _last_logged_press:
        _last_logged_press = button.pressed
        _log("przycisk: " + ("WCISNIETY" if button.pressed else "zwolniony"))

    if not button.pressed:
        # Releasing clears the lock and ends any manual run.
        _manual_locked = False
        if _manual_active:
            main_pump.off()
            _manual_active = False
            _log("POMPA STOP (puszczono przycisk)")
        return

    if _manual_active and not main_pump.running:
        # Still held, but the cut-off timer stopped it. Latch until release.
        _manual_active = False
        _manual_locked = True
        _log("POMPA STOP (limit {}s) - czekam na puszczenie".format(
            config.PUMP_MANUAL_MAX_RUN_S))
        print("[manual] safety limit reached - release the button to run again")
        return

    if button.held and not _manual_active and not _manual_locked:
        main_pump.arm()
        if main_pump.on(max_run_s=config.PUMP_MANUAL_MAX_RUN_S):
            _manual_active = True
            _log("POMPA START (po {:.1f}s trzymania)".format(button.held_s))
            print("[manual] started by button")
        else:
            _log("POMPA ODMOWA STARTU (nieuzbrojona)")


def shutdown() -> None:
    """Leave the hardware in a safe, quiet state."""
    for p in (main_pump, mixer_pump):
        if p is not None:
            p.off()
    if ui is not None:
        ui.notice("ZATRZYMANY", "pompy: stop")
    if led is not None:
        led.off()


def run_forever(period_s: float = config.LOOP_PERIOD_S) -> None:
    """Main loop.

    Polls the button and keeps the display and LED in step with the hardware.
    Sensors and the watering schedule slot in here later.
    """
    while True:
        handle_manual_button()
        ui.refresh()
        time.sleep(period_s)


def main() -> None:
    global led, display, ui, main_pump, mixer_pump, button

    led = StatusLed()

    # Claim the pump pins early: until this runs they float, held down only by
    # the external base resistors. Both pumps come up stopped.
    main_pump, mixer_pump = pump.build_pumps()
    button = HoldButton(config.PIN_BUTTON_MANUAL)

    display = Display()
    ui = Ui(display, led)
    ui.bind_pumps(main_pump, mixer_pump)
    ui.bind_button(button)

    ui.splash(config.SPLASH_HOLD_S)

    print("[main] display:", "ok" if display.ok else "unavailable")
    print("[main] pumps: main + mixer, stopped")
    print(
        "[main] manual button: GP{}, hold {}s, limit {}s".format(
            config.PIN_BUTTON_MANUAL,
            config.BUTTON_HOLD_S,
            config.PUMP_MANUAL_MAX_RUN_S,
        )
    )

    if not display.ok:
        # Not fatal — the controller must water plants with a dead panel — but
        # it should not pass silently either.
        print("[main] running without display")

    try:
        run_forever()
    except KeyboardInterrupt:
        shutdown()
        print("\n[main] stopped by user, pumps off")


main()
