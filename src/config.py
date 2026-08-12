"""Hardware configuration for the irrigation controller.

Single source of truth for pin assignments and hardware constants. Nothing in
here reaches out to the hardware — importing this module is always safe.
"""

# --- Identity, shown on the splash screen ---
# Kept to 16 characters: that is one full row of the 8x8 font on a 128 px panel.
SYSTEM_NAME: str = "THALLO"
SYSTEM_SUBTITLE: str = "Nawadnianie"
SYSTEM_VERSION: str = "0.1"
SPLASH_HOLD_S: float = 2.0

# --- I2C bus (OLED, and later BME280) ---
# GP14/GP15 are the I2C1 SDA/SCL pair on RP2040. The order is fixed by the
# silicon: even pin = SDA, odd pin = SCL. Swapping them silently yields an
# empty bus scan, which looks exactly like a disconnected display.
# GP17/GP21 are NOT available here — they drive transistor bases.
I2C_ID: int = 1
PIN_SDA: int = 14
PIN_SCL: int = 15
I2C_FREQ: int = 400_000

# --- SSD1306 OLED ---
OLED_ADDR: int = 0x3C
OLED_WIDTH: int = 128
OLED_HEIGHT: int = 32
OLED_LINE_SPACING: int = 12  # 8 px font + 4 px gap -> 3 readable rows on 32 px

# --- Status LED (bi-colour, common cathode, lit by a high level) ---
# Note: the schematic labels GP18 as LED_OK (green) and GP19 as LED_AL (red).
# The wiring on the bench is the other way round, and the wiring wins.
PIN_LED_RED: int = 18
PIN_LED_GREEN: int = 19
LED_ACTIVE_HIGH: bool = True
LED_TICK_MS: int = 125  # 8 ticks per pattern -> 1 s cycle

# --- Pumps, via the 2-channel relay board ---
# Each channel goes GPIO -> 4.7k -> BC547 base -> relay IN. The transistor
# inverts the relay board's own active-low input, so from the Pico's side a
# HIGH means "pump running".
# Moved off GP16: that pin measured as unloaded (internal pull-up stayed high)
# while the identical GP17 channel pulled down through the transistor base, and
# the relay never fired. GP21 reads loaded, like the working channel.
PIN_PUMP_MAIN: int = 21  # main pump: tank -> plants (irrigation)
PIN_PUMP_MIXER: int = 17  # mixer pump: stirs the nutrient solution in the tank
PUMP_ACTIVE_HIGH: bool = True

# Hard limits enforced by a background timer, not by the control loop.
# Deliberately short until the real hydraulics are measured.
PUMP_MAIN_MAX_RUN_S: int = 10
PUMP_MIXER_MAX_RUN_S: int = 30

# --- Manual button (SW1, "pompa na zadanie") ---
# Switch shorts the pin to ground: HIGH at rest, LOW when pressed. The internal
# pull-up is enabled in code, so the external R12 is optional here.
# NOTE: the schematic assigns GP13 to the HC-SR04 ECHO line. When the level
# sensor goes in, one of the two has to move.
PIN_BUTTON_MANUAL: int = 13
BUTTON_ACTIVE_LOW: bool = True
# The RC network only filters ~200 us, so this window carries the debounce on
# its own. 40 ms clears typical contact bounce with margin and is still far
# below human reaction time.
BUTTON_DEBOUNCE_MS: int = 40
# Hold this long before the pump starts — long enough that a brush against the
# button cannot trigger it, short enough not to feel broken.
BUTTON_HOLD_S: float = 3.0
# Ceiling for a manual run, enforced even while the button stays pressed. Guards
# against a jammed switch or something resting on it.
PUMP_MANUAL_MAX_RUN_S: int = 60

# Diagnostic: append every button state change to BUTTON_LOG_FILE on flash.
# Survives resets and needs no host attached, which makes it the only reliable
# way to see what the button did while nobody was watching. Turn off once the
# wiring is trusted — it costs a flash write per press.
BUTTON_DEBUG_LOG: bool = False
BUTTON_LOG_FILE: str = "btnlog.txt"

# --- Main loop ---
# 20 Hz. Driven by the button, not the screen: at 5 Hz the pump could keep
# running up to 200 ms after release, which is felt. Refreshing the display this
# often is free — it skips any frame whose content did not change, so an idle
# controller puts no traffic on the bus at all.
LOOP_PERIOD_S: float = 0.05
