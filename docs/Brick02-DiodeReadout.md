# Brick02-DiodeReadout

A 2-wire sensor measured with 10 µA of excitation. A 24-bit ADS1220 reads the
voltage across whatever is in the terminal block while a Howland source
drives a constant current through it, so a reading gives you the voltage, the
current *actually measured*, and their ratio.

Measuring the current rather than trusting it is the design: the excitation
comes from 1.25 V across R7 (nominal 125 kΩ), and the reading divides by what
the ADC saw on the current-sense channel.

`example_script.py` shows every call. This explains the ones with a reason
behind them.

## `read()` is not the three getters

```python
diode.read()
# {'voltage': 2.49999905, 'current': 6.37e-10, 'resistance': 3.93e+09,
#  'status': 'open', 'current_age': None}
```

All the numbers come from the same pair of ADC codes, so they agree with each
other, and it is one round trip. Calling `get_voltage()`, `get_current()` and
`get_resistance()` separately gives you numbers from three different moments,
which will not quite divide. And `status` is not available any other way.

## Check `status` first

| | |
| --- | --- |
| `ok` | the numbers mean what they say |
| `open` | nothing in the terminal block, so the Howland loop cannot close and the diode channel sits at full scale |
| `short` | the sensor voltage is below 5 mV |
| `current_fault` | the measured excitation is more than 20 % off nominal |

`open` is the one you will see on a bare board, and it is why an untouched
brick reports about 2.5 V and billions of ohms rather than an error.

## Continuous conversion, and readings that are too fresh

The ADC converts continuously, so a reading takes the conversion that has
already finished rather than starting one: 8.3 ms instead of 83 ms, nearly
all of it the USB round trip.

With one exception: the first `get_voltage()` after anything that measured
the current takes about 70 ms. Measuring the current moves the ADC's input
to the current channel and back, which restarts its filter, so there is no
finished voltage conversion to hand over until the next one completes.

The cost is that a value can be up to one conversion period old — 50 ms at
the default 20 SPS — and **reading faster than that hands you the same
conversion again.** Back-to-back readings then show a spread of exactly zero,
which looks like a perfect instrument and measures nothing.

Space repeatability samples by at least one conversion period, or use
`set_averaging()`, which paces its own reads and so is honest.

```python
diode.get_continuous()        # True
diode.set_continuous(False)   # back to start-a-conversion-and-wait, 83 ms
```

Continuous mode was checked against the single-shot path on hardware
(2026-11-06) and agrees to 3 ppm on the 5 V rail and 4 ppm on the 2.500 V
reference — the two channels with a known value to check against.

## The excitation current: the one setting worth understanding

A resistance is a voltage divided by a current, and **out of the box this
brick measures both every time you ask.** That is why `get_resistance()` is
slow, and it is the default on purpose: nothing you read was divided by a
number you did not watch being measured.

Measured at the default 20 SPS:

| call | measured every reading (default) | holding a stored current |
| --- | --- | --- |
| `get_voltage()` | 8.3 ms | 8.6 ms |
| `get_current()` | 87.9 ms | 6.3 ms |
| `get_resistance()` | 157.3 ms | 9.2 ms |
| `read()` | 157.4 ms | 16.8 ms |

`get_voltage()` is the same either way — it has no denominator. Everything
that divides by the current is about **17× slower**, because the ADS1220 has
no channel sequencer: the multiplexer physically moves to the current-sense
channel, the filter resettles, and it moves back.

### Allowing a stored current

```python
diode.get_current_max_age()      # 0.0 — the default: measure it every reading
diode.set_current_max_age(60)    # a stored current up to 60 s old will do
diode.set_current_max_age(None)  # never re-measure it
diode.measure_current()          # force a fresh one now
diode.get_held_current()         # {'current', 'age', 'max_age'}
```

**Here the 17× is nearly free, which is why it is worth knowing about.** The
current comes from a Howland source, and a current source does not care what
voltage the diode develops.

Nor do the REF3425 and R7 drifting matter, though it is natural to assume
they would. The 1.25 V that sets the current comes from the same REF3425 the
ADC reads the current against, so a reference drift moves the setpoint and
the measurement together; and an R7 drift changes the real current while the
reading divides by the calibrated R7 either way, so it moves a held and a
fresh reading alike. What a stored current misses is only the Howland
source's own error: its amplifiers' offset drift, and how far the current
moves as the diode voltage changes. That last is set by the source's output
impedance, which has not been measured yet.

`get_held_current()` reports `None` for the current and its age at a limit of
0, because then nothing is stored: every reading measures its own, and
`measure_current()` measures without keeping. The `age` is the point once you
do allow a stored one — it is the age of the denominator of your last
resistance reading.

It is a **maximum age** rather than a period because nothing runs in the
background. The limit is checked where a reading needs the current, so it
bounds how stale a reading's denominator can be rather than scheduling
anything.

### The bridge is a different trade

Brick03 has the same setting, and the circuit makes it a different decision.
Here the excitation is a current source, so holding costs next to nothing
whatever the sensor does. There the reference shares a current loop with the
sensor, so what holding costs depends on how far the sensor moves: a few ppm
parked, up to 1692 ppm across a 1 k to 2.6 k swing at excitation 1 — for a
speed-up of only about 2× rather than 17×. See
[Brick03-ACResistanceBridge.md](Brick03-ACResistanceBridge.md).

## Averaging and data rate

```python
diode.set_averaging(10)   # quieter, proportionally slower
diode.set_data_rate(20)   # slower is quieter
```

The data rate also sets how stale a reading can be, since a conversion period
is 1/rate: 50 ms at 20 SPS, 1 ms at 1000. Lowering the rate averages in
hardware and is more efficient per unit time than averaging in software.

Note `set_averaging()` affects readings, not `_offset_code()`, which always
takes a single sample.

## Calibration

```python
diode.set_calibration(sense_resistor=125043.70129,  # R7, nominal 125 k
                      vref=2.50035,
                      voltage_offset=-1.6687e-05,
                      current_offset=0.0,
                      notes='against a 3458A')
diode.erase_calibration()   # back to nominal values
```

Every constant is optional and an uncalibrated brick falls back to nominal
values, so a new board works before it has ever been calibrated.

### Calibrating it yourself

Up to three steps, each needing more equipment than the last. Do them in
order; any you stop after leaves the brick better than it was.

| Step | Fixes | Needs |
| --- | --- | --- |
| 1 | the voltage zero | a short piece of wire |
| 2 | resistance | one precision resistor |
| 3 | absolute voltage | a 6½-digit bench meter |

For the resistor: about 100 kΩ, with a known value good to 0.01% or better,
ideally from a calibration certificate. 100 kΩ puts about 1 V across it at
10 µA, close to where a diode thermometer works; anything up to about
200 kΩ stays inside the 2.5 V range.

Start from nominal values, and average so each reading is quieter:

```python
diode.erase_calibration()
diode.set_averaging(10)
```

**1. Zero.** Put the wire across the terminal, pin 1 to pin 2. `read()`
will say `status` is `'short'`, which is expected here.

```python
V0 = diode.get_voltage()                 # e.g. -1.67e-05
diode.set_calibration(voltage_offset=V0)
```

Take it a few times: the readings should agree to a few µV, and be within
about ±50 µV of zero. Much more than that means the wire is not making a
good short.

**2. Resistance.** Swap the wire for the precision resistor.

```python
R_known = 100004.2                       # ohms, from its certificate
R_read = diode.get_resistance()          # e.g. 99968.3
diode.set_calibration(sense_resistor=125000 * R_known / R_read)
diode.get_resistance()                   # should now read R_known
```

After this step resistance is right whether or not you do step 3. It is a
ratio of two readings taken against the same reference, so the reference
voltage cancels out of it.

The stored `sense_resistor` will not be exactly R7's true value: it also
soaks up the current channel's small offset, which is why `current_offset`
can stay at 0. The excitation current never changes, so the two cannot be
told apart and do not need to be.

**3. Absolute voltage (optional).** Leave the resistor in, connect the meter
across the same two pins, and read the brick and the meter together:

```python
V1 = diode.get_voltage()                 # the brick, e.g. 0.999905
M1 = 1.000045                            # the meter
diode.set_calibration(vref=2.5 * M1 / V1)
```

This is the step that matters for diode thermometry, because a diode
thermometer is read by its voltage. Without it, voltage and current are both
off by the REF3425's own tolerance, up to 0.05% -- about 0.8 mV at 1.6 V.
With only a handheld meter, skip it: a handheld is no better than that.

The meter draws a little current, so the voltage is a hair lower while it is
connected. That does not matter: the brick is measuring the same two pins at
the same moment, so the comparison is still exact.

Finally put averaging back, and look at what was stored:

```python
diode.set_averaging(1)
diode.get_calibration()
```

## `reset()`

```python
diode.reset()   # 20 SPS, no averaging, excitation measured every reading
```

The way back if you have lost track of how the brick is set up. The one worth
knowing about: if something set a `max_age` to make `get_resistance()` fast,
this puts it back to 0 and resistance readings go from 9.2 ms to 157.3 ms.
That is the honest default returning, not a fault.

Calibration survives, restored from the brick's own EEPROM exactly as at
boot, and the brick stays identified — this is not a factory reset. It also
re-runs the brick's startup, which checks the SPI path answers, so it is the
call that tells you the brick still works: it raises if the chip does not
respond.
