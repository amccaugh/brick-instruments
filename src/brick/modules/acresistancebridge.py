"""Brick03-ACResistanceBridge: 4-wire resistance, current-reversing excitation.

An AD7195 measures the voltage across the sensor and the voltage across an
on-board 47 kohm reference resistor; the resistance is the ratio of the
two. Reversing the excitation current every cycle cancels thermocouple
voltages, leakage and ADC offsets, which is what makes it usable for a
cryogenic sensor on long leads.

Terminal block J11 is 1 = +I, 2 = +V, 3 = -V, 4 = -I. Four-wire if you can;
with a two-lead part, bridge 1-2 at one end and 3-4 at the other.

Verified on hardware 2026-11-05 against a 2699.3 ohm reference: 2698.4 ohm,
inside the reference resistor's own 0.1%. That was the first build (R27 =
4.7 k, ten times more current); boards from Nov 2026 have R27 = 47 k and
excitations from 528 nA down to 17.7 nA.
"""

from .base import BrickModule

__all__ = ['ACResistanceBridge']


class ACResistanceBridge(BrickModule):
    """A Brick03 in one slot."""

    FIRMWARE_TYPE = 'ACResistanceBridge'
    CALIBRATION_KEYS = ('sense_resistor', 'excitation_offsets')

    # ----------------------------------------------------------- measurement
    #
    # The ADC converts continuously, so a reading takes whatever has already
    # landed rather than starting a conversion: about 9 ms, which is the USB
    # round trip. A new sample arrives every 320 ms per channel at the
    # default age limit of 0, or every 80 ms where a stored reference is
    # allowed, so reading faster than that returns
    # the same conversion again -- back-to-back readings give a spread of
    # exactly zero, which looks like a perfect instrument and measures
    # nothing. Space repeatability samples by at least one channel period.

    def get_resistance(self):
        """Ohms, from the samples the ADC has already produced."""
        return float(self._query('RES?', timeout=30.0))

    def read(self):
        """Resistance plus the settings behind it and the sample ages.

        The ages matter: a reading uses the most recent sample of each
        channel rather than waiting for fresh ones, so this is how you see
        how stale each half of the ratio is.
        """
        return self._query_literal('READ?', timeout=30.0)

    def get_excitation(self):
        """The excitation in use, 1 (most current) to 4 (least)."""
        return int(self._query('EXCITATION?'))

    def set_excitation(self, excitation):
        """Pick the excitation, 1 (most current) to 4 (least).

        Use the lowest-numbered excitation whose ceiling accommodates the
        sensor -- 55.7 k, 166 k, 554 k, 1.66 M. More current means more
        signal: on a sensor near excitation 1's ceiling, excitation 1 measures
        about 33 ppm peak to peak against excitation 4's 865 ppm. The
        excitations extend the span, they do not improve accuracy at a given
        resistance.
        """
        return int(self._query(f'EXCITATION {int(excitation)}', timeout=30.0))

    def list_excitations(self):
        """Every excitation, as ``{number: {...}}``.

        ``excitation_current_amps`` is what that excitation drives through the
        sensor, and ``max_measurable_resistance_ohms`` is the largest sensor
        it can still read -- the ceiling to compare your sensor against when
        picking one. Both name their unit because neither is the only thing
        on this brick called a current or a resistance: ``read()`` uses
        ``current`` for the age in seconds of the reference channel.
        """
        return self._query_literal('EXCITATION:LIST?')

    def reset(self):
        """Back to the boot defaults: excitation 4, gain 128, no averaging.

        Excitation 4 is the power-up state because it drives the least
        excitation current, 17.7 nA, which is the safe thing to put into a
        sensor you have not identified yet. No sensor goes out of range
        going there -- excitation 4 has the highest ceiling at 1.66 M -- so
        what a reset costs you is resolution rather than correctness: a
        small sensor reads about 865 ppm peak to peak at excitation 4
        against 33 ppm at excitation 1. Set the excitation again afterwards
        and the noise goes away.

        The reference goes back to being measured on every reading, which
        is the exact-ratio default. Calibration survives; see
        BrickModule.reset().
        """
        return BrickModule.reset(self)

    def get_averaging(self):
        """Conversions averaged per reading, on each channel."""
        return int(self._query('NAVG?'))

    def set_averaging(self, samples):
        """Average this many conversions of each channel per reading.

        Both halves of the ratio are averaged, which matters: they
        contribute comparable noise, so averaging the sensor alone barely
        helps. Each sample above the first has to be a genuinely new
        conversion, so 10 takes about 3.2 s at the default age limit.
        This is the only noise control on offer: the data rate is fixed at
        the firmware's filter setting, and no call changes it.
        """
        return int(self._query(f'NAVG {int(samples)}'))

    def _get_gain(self):
        """PGA gain. Always 128 unless _set_gain() has lowered it.

        Underscored for the same reason as _set_gain(): since nothing you
        would do on purpose moves it off 128, reading it back only tells
        you something while you are chasing a problem.
        """
        return int(self._query('GAIN?'))

    def _set_gain(self, gain):
        """Set the PGA gain. 128 is both the default and the maximum.

        Underscored because there is no reason to turn it down: 128 is the
        most gain the AD7195 has, and this bridge's signal is small enough
        to want all of it. Lowering it costs resolution and buys nothing
        you would ask for, so the only honest use is chasing a problem --
        proving a reading is not an input-range artefact, say. Changing it
        also recalibrates, hence the long timeout.

        reset() puts it back to 128 along with everything else.
        """
        return int(self._query(f'GAIN {int(gain)}', timeout=30.0))

    # ------------------------------------------------- the excitation current

    def get_reference_max_age(self):
        """The oldest reference a reading may divide by, in seconds.

        ``None`` means it is never re-measured.
        """
        seconds = float(self._query('REF:AGE?'))
        return None if seconds == float('inf') else seconds

    def set_reference_max_age(self, seconds):
        """Set the oldest reference a reading may divide by.

        One number rather than a mode and an interval, because the two
        were never independent -- the interval did nothing while every
        reading measured the reference afresh. For the same reason there
        is no mode reported back: the limit is the whole of the fact, and
        a second vocabulary for it ('tracked', 'held') only invited the
        question of which one to believe.

        ``0`` (the default) converts both channels in turn and divides one
        by the other, so the supply, the excitation resistors and the PGA
        gain all cancel exactly. 320 ms per channel. R27 is the one thing
        that never cancels, held or not: the reading is a ratio against
        it, which is why it is the constant you calibrate.

        A finite limit measures the reference once, keeps it until it is
        that old, and converts only the sensor: 80 ms per sample, and
        quieter too, because a fixed reference contributes no noise to the
        ratio where a freshly measured one does. What it gives up is the
        cancellation, and the error is whatever moved the loop resistance
        since -- over a 1 k to 2.6 k sensor swing that is about 170 ppm on
        excitation 3 but 1692 ppm on excitation 1.

        Those figures are the cost of the sensor *moving*, though, not a
        standing penalty. On a parked 2698 ohm sensor at excitation 1,
        holding agreed with tracking to a few ppm and scattered less --
        2.2 ppm against 2.6 to 5.2 ppm, which held in three runs of three.
        The difference between the means needed a tracked-held-tracked run
        to pin down at all, since drift between blocks exceeds it: call it
        -3.1 ppm, not a bias with a dependable sign. So what this limit
        really asks is how much sensor movement you will accept in the
        denominator, which on a slow sweep is a fraction of the headline
        number.

        ``None`` never re-measures it.

        The limit is checked where a reading needs the reference, not by a
        timer, so it bounds how stale the denominator can be rather than
        scheduling anything -- which is why it is a maximum age and not a
        period.
        """
        seconds = float('inf') if seconds is None else float(seconds)
        got = float(self._query(f'REF:AGE {seconds}', timeout=30.0))
        return None if got == float('inf') else got

    def measure_reference(self):
        """A fresh reference code.

        Where a stored reference is allowed this re-measures it and keeps
        the result, about 0.3 s. At the default limit of 0 nothing is kept,
        since every reading measures its own, so this hands back the newest
        reference sample the ADC has produced.
        """
        return float(self._query('REF', timeout=30.0))

    def get_reference(self):
        """``{'code', 'age', 'max_age'}`` for the stored reference.

        ``code`` is None when nothing is stored, which is what a maximum
        age of 0 means: every reading measures it afresh.
        """
        return self._query_literal('REF?')

    # ----------------------------------------------------- test and registers

    def _calibrate(self):
        """Run the ADC's internal zero-scale calibration on both channels.

        Full-scale calibration is skipped: the AD7195 cannot do it at gain
        128, and it is not needed because a gain error divides out of the
        ratio.
        """
        return self._query('CAL', timeout=30.0)

    def _chip_id(self):
        """The AD7195's ID register. 0xA6 is the part this board uses."""
        return self._query('ID?')

    def _status_byte(self):
        """The status register: ready, error and no-reference flags.

        The no-reference bit is the useful one. REFIN+/- are the bridge
        nodes, which only move when the AC excitation switches the
        H-bridge, so losing the reference means the excitation has stopped.
        """
        return self._query('STAT?')

    def _register(self, number, value=None, width=None):
        """Read or write an AD7195 register, by number.

        A width reads that many bytes, which is how to see the status byte
        the chip appends to the data register: ``register(3, width=4)``.
        """
        if value is not None:
            return self._query(f'REG {number} {value}')
        if width is None:
            return self._query(f'REG? {number}')
        return self._query(f'REG? {number} {width}')
