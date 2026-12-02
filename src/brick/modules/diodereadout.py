"""Brick02-DiodeReadout: a 2-wire sensor measured with 10 uA of excitation.

A 24-bit ADS1220 reads the voltage across whatever is in the terminal block
while a Howland source drives a constant current through it, so a reading
gives you the voltage, the current actually measured, and their ratio.

The ADC converts continuously, so a voltage reading takes whatever has
already landed rather than starting a conversion: 8.3 ms, nearly all of it
the USB round trip.

The excitation current is re-measured on every reading that needs it,
which is the slow part and the honest default -- a resistance reading is
157 ms because it divides by a current it just measured, rather than 9 ms
dividing by a stored one. The current here is stable enough that storing
it costs only ppm, so that 17x is available whenever you want it; see
set_current_max_age(), which says what you are trading. Note a voltage
reading is unaffected either way, because it has no denominator.

Verified on hardware 2026-11-06. Continuous mode agrees with the
single-shot path to 3 ppm on the 5 V rail and 4 ppm on the 2.500 V
reference, which are the two channels with a known value to check against.
Timings measured 2026-11-07.
"""

from .base import BrickModule

__all__ = ['DiodeReadout']


class DiodeReadout(BrickModule):
    """A Brick02 in one slot."""

    FIRMWARE_TYPE = 'DiodeReadout'
    CALIBRATION_KEYS = ('sense_resistor', 'vref', 'voltage_offset',
                        'current_offset')

    # ----------------------------------------------------------- measurement

    def read(self):
        """Voltage, current, resistance and a status word, in one go.

        One round trip, and all four numbers come from the same pair of
        codes, so they are mutually consistent; asking separately gives you
        numbers from three different moments. ``status`` is not available
        any other way, and ``current_age`` says how old the current
        behind the ratio is -- None at the default age limit of 0, where
        nothing is stored because every reading measures it.

        Check ``status`` before trusting the numbers: 'open' means nothing
        is in the terminal block, so the Howland loop cannot close and the
        diode channel sits at full scale. Also 'short' and 'current_fault'.
        """
        return self._query_literal('READ?')

    def get_voltage(self):
        """Volts across the sensor, from a conversion already finished.

        The ADC converts continuously, so this takes the latest completed
        conversion rather than starting one: about 8 ms, all USB. The
        trade is that the value can be up to one conversion period old --
        50 ms at the default 20 SPS -- and that reading faster than the
        data rate hands you the *same* conversion again, so back-to-back
        readings can show a spread of exactly zero. Space repeatability
        samples by at least a conversion period, or use set_averaging(),
        which paces its own reads.
        """
        return float(self._query('VOLT?'))

    def get_current(self):
        """The excitation current, in amps.

        By default this is measured now, which costs a MUX excursion:
        87.9 ms, because the ADS1220 has no channel sequencer and the
        multiplexer has to physically move and the filter resettle.

        Once set_current_max_age() allows a stored current, this returns
        it in 6.3 ms instead; get_held_current() then gives its age.
        measure_current() always forces a fresh one.
        """
        return float(self._query('CURR?'))

    def get_resistance(self):
        """Ohms, as the measured voltage over the measured current.

        The slowest call on this brick by default, at 157.3 ms, because it
        measures both halves of the ratio and the current costs a MUX
        excursion in each direction. Allowing a stored current with
        set_current_max_age() takes it to 9.2 ms, as fast as a voltage.
        """
        return float(self._query('RES?'))

    def _codes(self):
        """Raw ADC codes, for when a reading looks wrong."""
        return self._query_literal('CODE?')

    def reset(self):
        """Back to the boot defaults: 20 SPS, no averaging, current measured.

        The one most worth knowing about is the excitation current: if
        something set a max_age to make get_resistance() fast, this puts
        it back to 0, and resistance readings go from 9.2 ms back to
        157.3 ms. That is the honest default returning, not a fault.

        Calibration survives; see BrickModule.reset().
        """
        return BrickModule.reset(self)

    def get_averaging(self):
        """Conversions averaged per reading."""
        return int(self._query('NAVG?'))

    def set_averaging(self, samples):
        """Average this many conversions per reading: quieter, slower."""
        return int(self._query(f'NAVG {int(samples)}'))

    def get_data_rate(self):
        """ADC output rate in samples per second."""
        return int(self._query('RATE?'))

    def set_data_rate(self, rate):
        """Set the ADC output rate. Slower is quieter.

        It also sets how stale a reading can be, since a conversion period
        is 1/rate: 50 ms at 20 SPS, 1 ms at 1000.
        """
        return int(self._query(f'RATE {int(rate)}'))

    # ------------------------------------------------- the excitation current

    def get_current_max_age(self):
        """The oldest current a reading may divide by, in seconds.

        ``None`` means it is never re-measured.
        """
        seconds = float(self._query('CURR:AGE?'))
        return None if seconds == float('inf') else seconds

    def set_current_max_age(self, seconds):
        """Set the oldest current a reading may divide by.

        ``0`` is the default: the current is measured on every reading
        that divides by it, so nothing you read was divided by a number
        you did not watch being measured. It costs a MUX excursion,
        because the ADS1220 has no channel sequencer.

        ``60`` says a stored current up to a minute old will do. ``None``
        never re-measures it. Measured, on the default 20 SPS:

            call             max_age=0   max_age=60
            get_voltage         8.3 ms       8.6 ms
            get_current        87.9 ms       6.3 ms
            get_resistance    157.3 ms       9.2 ms
            read()            157.4 ms      16.8 ms

        A voltage is unaffected -- it has no denominator. Everything else
        is roughly 17x, which is worth having once you know what it costs
        you, and what it costs is small here: the current comes from a
        Howland source set by 1.25 V across R7, and a current source does
        not care what voltage the diode develops. Nor do the REF3425 and R7
        drifting matter: the 1.25 V comes from the same REF3425 the ADC
        reads the current against, and an R7 drift moves a held and a fresh
        reading alike. What a stored current misses is the Howland source's
        own error -- its amplifiers' offset drift, and how far the current
        moves as the diode voltage changes, which has not been measured.

        Contrast the bridge's set_reference_max_age(), where holding buys
        only 2x and its cost depends on how far the sensor moves.
        """
        seconds = float('inf') if seconds is None else float(seconds)
        got = float(self._query(f'CURR:AGE {seconds}'))
        return None if got == float('inf') else got

    def measure_current(self):
        """Measure the excitation current now, in amps.

        Kept as the stored current only where set_current_max_age() allows
        one; at the default of 0 every reading measures its own anyway.
        """
        return float(self._query('CURR:MEAS'))

    def get_held_current(self):
        """``{'current', 'age', 'max_age'}`` for the stored current.

        The age is the point: once set_current_max_age() allows a stored
        current, a reading divides by it rather than by a fresh one, and
        this is how you see how old that denominator is. On the default
        max_age of 0 every field but max_age is None: nothing is stored,
        because every reading measures its own.
        """
        return self._query_literal('CURR:HELD?')

    def get_continuous(self):
        """True when the ADC is converting continuously."""
        return int(self._query('CONT?')) == 1

    def set_continuous(self, enabled=True):
        """Turn continuous conversion on or off.

        Off returns the brick to starting a conversion and waiting for it:
        83 ms for a voltage instead of 8, in exchange for a reading that
        is definitely fresh rather than up to a conversion period old.
        Worth having as a fallback and for a measurement where the age of
        the sample matters more than the rate.
        """
        reply = self._query(f'CONT {int(bool(enabled))}', timeout=20.0)
        return int(reply) == 1

    # ------------------------------------------------------ test and monitors

    def self_test(self):
        """Check the SPI path and the brick's own supplies.

        Reads the ADC's registers back and measures the isolated 5 V rail
        and the 2.500 V reference through the ADC's own monitors, so it is
        valid with nothing connected.

        ``tests_pass`` is the one entry to branch on. ``failures`` lists the
        reasons when it is False and is empty when True, and the rails come
        back as ``5v_supply_voltage`` and ``2.5v_reference_voltage``.
        """
        return self._query_literal('TEST?')

    def _offset_code(self):
        """The shorted-input reading, in ADC codes."""
        return int(self._query('ADC:OFFSET?'))

    def _adc_registers(self):
        """All four ADS1220 configuration registers, as hex."""
        return self._query('ADC:REG?')
