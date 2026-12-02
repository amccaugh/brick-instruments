"""What every brick module has in common.

Each module talks to its own slot through the mainframe's connection, so it
holds a reference to the ``Brick`` rather than a serial port of its own.
That is also what lets calibration live here: writing it is really a
mainframe-level EEPROM operation, and hiding that is the point of the
package.
"""

from .. import eeprom
from ..errors import BrickError

__all__ = ['BrickModule']


class BrickModule:
    """A brick in one slot of a mainframe."""

    #: The name the firmware stores in the brick's ID EEPROM. It is the
    #: class name and the board's name too -- one name for one thing.
    FIRMWARE_TYPE = None

    #: Calibration constants this brick understands. Validating against
    #: this is why set_calibration belongs on the module and not on Brick:
    #: the keys are a property of the board, and a typo should be an error
    #: rather than a key silently stored and never read.
    CALIBRATION_KEYS = ()

    def __init__(self, brick, slot):
        self._brick = brick
        self._slot = slot

    def __repr__(self):
        return f'{type(self).__name__}(slot={self._slot})'

    # ------------------------------------------------------------ plumbing

    def _query(self, command, timeout=None):
        return self._brick._query_slot(self._slot, command, timeout=timeout)

    def _query_literal(self, command, timeout=None):
        from ..mainframe import parse_literal
        return parse_literal(self._query(command, timeout=timeout))

    # -------------------------------------------------------------- basics

    def identify(self):
        return self._query('*IDN?')

    def type(self):
        """The brick type, as the firmware names it.

        Answered from the class rather than the board: it is fixed for the
        life of the object, since a slot whose type changed would be a
        different object after rescan_slots(). A method all the same, so
        that everything on a brick is called the same way and nothing
        invites assignment.
        """
        return self.FIRMWARE_TYPE

    def slot(self):
        """Which slot of the mainframe this brick is in, 1 to 4."""
        return self._slot

    def usable(self):
        """True on a real brick, False on the slot placeholders.

        Worth testing before measuring with whatever came out of
        slots, since an unprovisioned or unrecognised brick is an
        object rather than None.
        """
        return True

    def help(self):
        """Every command this brick accepts."""
        return self._query('HELP')

    def _restart(self):
        """Re-run the brick's startup, keeping its session settings.

        A diagnostic, for after _set_spi_mode() or while chasing a fault.
        reset() runs the same startup and also puts the settings back, so
        it is the call for everything else. A second or so on the ADC
        bricks, which recalibrate.
        """
        return self._query('RESTART', timeout=20.0)

    def reset(self):
        """Put this brick back the way it came up at boot.

        Every operating setting you may have changed during a session goes
        back to its default -- data rate, averaging, excitation, how old
        an excitation current may be -- and the chip is reconfigured to
        match. Each brick's own reset() says what that means for it.

        Two things survive on purpose. **Calibration** is a property of
        the board rather than of the session, so it is restored from the
        brick's own EEPROM, exactly as it is at boot; erase_calibration()
        is how you drop it. And the brick stays **identified** -- this is
        not a factory reset, and there is no way to make a working brick
        stop being recognised by accident.

        It re-runs the brick's startup too, which reconfigures its chip and
        checks the SPI path answers, so this is also the call that tells
        you a brick still works: it raises if the chip does not respond.
        Use it when you have lost track of how a brick is configured, or
        doubt that it is alive.
        """
        return self._query('*RST', timeout=20.0)

    def _read_eeprom(self):
        """The brick's identity record, read off its own ID EEPROM.

        Only the type is stored there, and type() already has it, so this
        is for checking the record itself rather than for normal use.
        """
        return self._query_literal('EEPROM?')

    # --------------------------------------------------------- calibration

    def get_calibration(self):
        """The stored calibration record: constants, date and notes.

        Every field is optional. An uncalibrated brick falls back to
        nominal values and reports empty fields rather than failing, so a
        new board works before it has ever been calibrated.
        """
        return self._query_literal('CAL?')

    def set_calibration(self, notes=None, date=None, **constants):
        """Store calibration constants and make the brick use them.

        Keys are validated against this brick's CALIBRATION_KEYS, so a
        misspelling fails here instead of being written and never read.

        The reload at the end is not optional. The brick caches its
        constants at startup, so without it the EEPROM reads back correctly
        while the board goes on measuring with the old values -- which is
        the kind of error that does not look like one.
        """
        if not constants:
            raise BrickError('set_calibration needs at least one constant; '
                             f'this brick takes {self.CALIBRATION_KEYS}')
        unknown = sorted(set(constants) - set(self.CALIBRATION_KEYS))
        if unknown:
            raise BrickError(
                f'{type(self).__name__} has no calibration constant '
                + ', '.join(repr(key) for key in unknown)
                + f'; it takes {self.CALIBRATION_KEYS}')
        document = eeprom.merge_calibration(self._brick, self._slot,
                                            constants, notes=notes,
                                            date=date)
        self._reload_calibration()
        return document

    def _reload_calibration(self):
        """Make the brick re-read its stored calibration and apply it.

        Private because set_calibration() and erase_calibration() already
        do it, and those are the only ways the record normally changes. It
        is still needed by them, and by anything that writes the record
        behind the driver's back -- Brick._write_json(), or another host.
        """
        return self._query_literal('CAL:RELOAD')

    def erase_calibration(self):
        """Drop the stored calibration and return to nominal values.

        The identity record is untouched, so the brick stays identified.
        """
        self._brick._erase_record(self._slot, 'data')
        return self._reload_calibration()

    # ---------------------------------------------------------- diagnostics

    def _get_spi_mode(self):
        """SPI mode. Each brick's chip has one correct value."""
        return int(self._query('SPI:MODE?'))

    def _set_spi_mode(self, mode):
        """Change the SPI mode. For chasing a bus problem, not normal use.

        Applies from the next transaction. _restart() afterwards
        reconfigures the chip under the new mode, since whatever was
        written to it under the old one may not have landed.
        """
        return int(self._query(f'SPI:MODE {int(mode)}'))

    def _get_spi_baudrate(self):
        """SPI clock in Hz. 1 MHz by default."""
        return int(self._query('SPI:BAUD?'))

    def _set_spi_baudrate(self, baudrate):
        """Change the SPI clock. 4 MHz is a sensible ceiling."""
        return int(self._query(f'SPI:BAUD {int(baudrate)}'))
