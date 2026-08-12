"""SSD1306 OLED wrapper.

Design rule: the display is purely informational, so a missing or broken panel
must never propagate an exception into the control loop. Every method degrades
to a no-op and reports failure through the return value instead.
"""

from machine import I2C, Pin

import ssd1306

import config

_FONT_W: int = 8  # framebuf built-in font is 8x8
_FONT_H: int = 8


class Display:
    """128x32 SSD1306 over I2C, safe to use when the panel is absent.

    Attributes:
        ok: True when the panel answered on the bus and was initialised.
    """

    def __init__(
        self,
        i2c_id: int = config.I2C_ID,
        sda: int = config.PIN_SDA,
        scl: int = config.PIN_SCL,
        freq: int = config.I2C_FREQ,
        addr: int = config.OLED_ADDR,
        width: int = config.OLED_WIDTH,
        height: int = config.OLED_HEIGHT,
        spacing: int = config.OLED_LINE_SPACING,
    ) -> None:
        self.width = width
        self.height = height
        self.addr = addr
        self.ok = False
        self._spacing = spacing
        self._oled = None
        # Last frame rendered, so an unchanged frame skips the I2C transfer.
        self._last: tuple = ()

        try:
            i2c = I2C(i2c_id, sda=Pin(sda), scl=Pin(scl), freq=freq)
            present = i2c.scan()
            if addr not in present:
                raise OSError(
                    "no device at 0x{:02X} (bus: {})".format(
                        addr, [hex(a) for a in present]
                    )
                )
            self._oled = ssd1306.SSD1306_I2C(width, height, i2c, addr=addr)
            self.ok = True
        except Exception as exc:  # noqa: BLE001 - display must never break boot
            print("[display] unavailable:", exc)

    @property
    def max_rows(self) -> int:
        """How many text rows fit at the configured spacing."""
        if self._spacing <= 0:
            return 1
        return max(1, (self.height - _FONT_H) // self._spacing + 1)

    def lines(self, *rows: str, force: bool = False) -> bool:
        """Render left-aligned text rows, one per argument.

        Repeating the previous frame is skipped unless `force` is set — a full
        128x32 refresh is ~0.5 KB over the bus and the control loop repaints
        far more often than the content actually changes.

        Returns:
            True when the panel now shows `rows`, False when it is unavailable.
        """
        if not self.ok:
            return False
        if not force and rows == self._last:
            return True

        def draw(oled) -> None:
            y = 0
            for row in rows[: self.max_rows]:
                oled.text(str(row), 0, y)
                y += self._spacing

        if self._render(draw):
            self._last = rows
            return True
        return False

    def center_lines(self, *rows: str, force: bool = False) -> bool:
        """Render text rows, each centred horizontally."""
        key = ("\x00center",) + rows
        if not self.ok:
            return False
        if not force and key == self._last:
            return True

        limit = max(1, self.width // _FONT_W)

        def draw(oled) -> None:
            y = 0
            for row in rows[: self.max_rows]:
                msg = str(row)[:limit]
                x = max(0, (self.width - len(msg) * _FONT_W) // 2)
                oled.text(msg, x, y)
                y += self._spacing

        if self._render(draw):
            self._last = key
            return True
        return False

    def banner(self, text: str, force: bool = False) -> bool:
        """Render a single line centred on both axes."""
        key = ("\x00banner", text)
        if not self.ok:
            return False
        if not force and key == self._last:
            return True

        msg = str(text)[: max(1, self.width // _FONT_W)]
        x = max(0, (self.width - len(msg) * _FONT_W) // 2)
        y = max(0, (self.height - _FONT_H) // 2)

        if self._render(lambda oled: oled.text(msg, x, y)):
            self._last = key
            return True
        return False

    def clear(self) -> bool:
        """Blank the panel."""
        if not self.ok:
            return False
        if self._render(lambda oled: None):
            self._last = ()
            return True
        return False

    def _render(self, draw) -> bool:
        """Clear the framebuffer, run `draw`, push it out.

        A failed transfer marks the panel dead rather than retrying forever —
        a display that stopped answering usually stays that way, and the
        control loop must not pay for its timeouts on every pass.
        """
        try:
            self._oled.fill(0)
            draw(self._oled)
            self._oled.show()
            return True
        except Exception as exc:  # noqa: BLE001 - see module docstring
            print("[display] render failed, disabling:", exc)
            self.ok = False
            return False
