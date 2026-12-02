"""Brick01-VoltageSource: an isolated +-10 V source, 18-bit.

An AD5781 drives a buffer, a PhotoMOS relay and then the BNC, so the output
can be disconnected without changing the set voltage. When changing voltage
on a live circuit, that ordering is the point: set the voltage with the
relay open, then close it.

Verified on hardware 2026-11-06. Writing 13 voltages across the full range
read back with a worst error of 38.1 uV, which is 0.50 LSB of an 18-bit
converter over 20 V and therefore pure quantisation; a meter on the BNC read
3.470 V for a 3.47 V request.
"""

from ..errors import BrickError
from .base import BrickModule

__all__ = ['VoltageSource']

VOLTAGE_MIN = -10.0
VOLTAGE_MAX = 10.0


class VoltageSource(BrickModule):
    """A Brick01 in one slot."""

    FIRMWARE_TYPE = 'VoltageSource'
    CALIBRATION_KEYS = ('gain', 'offset')

    # ------------------------------------------------------------- the output

    def set_voltage(self, volts):
        """Set the DAC, in volts, from -10 to +10.

        This does not connect the output: the relay is separate, so a
        voltage can be set before it is exposed to the circuit.
        """
        volts = float(volts)
        if not VOLTAGE_MIN <= volts <= VOLTAGE_MAX:
            raise BrickError(f'voltage must be between {VOLTAGE_MIN} and '
                             f'{VOLTAGE_MAX} V, got {volts}')
        return float(self._query(f'VOLT {volts}'))

    def get_voltage(self):
        """The voltage the DAC is set to, read back from its register.

        This is the AD5781's own register, not a measurement of the BNC, so
        it reports what the DAC was told rather than what the output is
        doing, and it reads the same whether the relay is open or closed.
        """
        return float(self._query('VOLT?'))

    def set_output(self, connected=True):
        """Connect or disconnect the BNC, via the PhotoMOS relay."""
        return int(self._query(f'OUTPUT {int(bool(connected))}'))

    def reset(self):
        """Open the relay, then take the output to 0 V.

        In that order, which is the point: the BNC is disconnected before
        the DAC register changes underneath it, so whatever is downstream
        never sees the transition.

        This brick has no rate, averaging or excitation to put back -- its
        state *is* the output -- so this is the call to reach for when you
        have lost track of what the source is driving.

        It gets there by re-running the brick's startup, as reset() does on
        every brick, so it also reloads calibration and proves the SPI path
        with a readback code, raising if the DAC does not answer. The relay
        opens before any of that and stays open until the DAC is at 0 V,
        so the BNC never sees the probe code.
        """
        return BrickModule.reset(self)

    def get_output(self):
        """True when the relay is connecting the output to the BNC."""
        return int(self._query('OUTPUT?')) == 1

    # ------------------------------------------------------------ diagnostics

    def _dac_control_register(self):
        """The AD5781's control register, as a bit string.

        Worth a look if the output misbehaves: it carries the linearity
        compensation for the +-10 V span, the coding mode, and whether the
        output is tristated or clamped to ground.
        """
        return self._query('DAC:CTRL?')
