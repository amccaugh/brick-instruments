# Brick03-ACResistanceBridge

A resistance bridge that excites the sensor with AC and reads it with a
24-bit AD7195. The AC excitation is an H-bridge reversing the current every
conversion, which cancels thermoelectric EMFs and the ADC's own offset drift —
the errors that dominate a DC measurement of a small resistance.

The reading is a **ratio**: the ADC converts the sensor channel and a
reference channel through the same signal path, and divides. That is what
makes the supply voltage, the excitation resistors and the ADC's own gain
cancel rather than appear in the answer.

The one thing that does not cancel is R27, the resistor the reference is
measured across. The reading is a ratio *against* it, so its true value — and
its 10 ppm/°C drift — scales every answer. That is why it is the constant you
calibrate.

`example_script.py` shows every call. This explains the ones with a reason
behind them.

## Excitations

```python
bridge.get_excitation()    # 4 at boot
bridge.set_excitation(1)
bridge.list_excitations()
# {1: {'excitation_current_amps': 5.28e-07,
#      'max_measurable_resistance_ohms': 55700},
#  2: {'excitation_current_amps': 1.77e-07,
#      'max_measurable_resistance_ohms': 166000},
#  3: {'excitation_current_amps': 5.31e-08,
#      'max_measurable_resistance_ohms': 554000},
#  4: {'excitation_current_amps': 1.77e-08,
#      'max_measurable_resistance_ohms': 1660000}}
```

**Use the lowest-numbered excitation whose ceiling fits your sensor**: more
current is more signal. Excitation 1 is about 33 ppm peak to peak,
excitation 4 about 865 ppm — a factor of 26.

The ppm figures in this document were measured on the first build (R27 =
4.7 k, ten times more current: 5.28 µA down to 177 nA) with a 2.7 kΩ sensor.
Boards from Nov 2026 have R27 = 47 k and ten times less current, for less
self-heating. A sensor ten times larger, 27 kΩ, sees the same signal and the
same noise; the same 2.7 kΩ sensor now reads about ten times noisier.

The boot default is **excitation 4**, which is the opposite of what you want
for signal and exactly what you want before you know what is connected:
17.7 nA is the least current the board can put into an unidentified sensor.
Set the excitation deliberately once you know.

## A reading is the latest sample, not a fresh one

```python
bridge.read()
# {'resistance': 2698.43, 'excitation': 1, 'samples': 1, 'continuous': True,
#  'sensor': 0.234, 'current': 0.073}
```

`sensor` and `current` are the **age in seconds** of each half of the ratio.
A reading takes the most recent sample of each channel rather than waiting
for new ones, which is why a call costs about 10.6 ms — the USB round trip —
rather than a conversion period.

That holds while you are reading regularly. A sample more than two channel
periods old is not used, so the first call after a pause of more than about
0.6 s waits for fresh ones: 100 to 500 ms, measured.

The consequence is the same trap as on the diode readout: reading faster than
a channel comes round hands you the same conversion again, and back-to-back
readings show a spread of exactly zero. Space repeatability samples by at
least one channel period. The ages in `read()` are how you tell.

## The reference, and what holding it costs

This brick re-measures its reference on every reading by default, which is
the one choice that needs no knowledge of your measurement. Raising it is a
deliberate trade rather than a mistake, but a different trade from the same
setting on the diode readout, for reasons the circuit decides.

```python
bridge.get_reference_max_age()      # 0.0 — the default
bridge.set_reference_max_age(60)    # a stored reference up to 60 s old
bridge.set_reference_max_age(None)  # never re-measure it
bridge.measure_reference()          # the newest code; kept, ~0.3 s, only
                                    # where max_age allows a stored one
bridge.get_reference()              # {'code', 'age', 'max_age'}
```

At a limit of 0 the ADC sequences both channels and divides one by the other,
so the supply, the excitation resistors and the PGA gain all cancel exactly.
**That cancellation is the whole idea of a bridge.**

Holding the reference keeps only the sensor channel converting, which gives up
the cancellation. The headline cost is large — about 170 ppm over a 1 k to
2.6 k sensor swing on excitation 3, and **1692 ppm on excitation 1**.

**But read that carefully: it is the cost of the sensor *moving*.** The stored
reference goes wrong because the sensor shares its current loop, so changing
the sensor changes the reference. A sensor sitting still does not move it at
all. Measured on the first build (see Excitations) on a parked 2698 Ω sensor at excitation 1, which is the worst
one for this, 20 readings a block:

| | scatter | vs tracking |
| --- | --- | --- |
| `max_age=0` (default) | 2.6–5.2 ppm | — |
| `max_age=60` | **2.2 ppm** | −3.1 ppm |

**A few ppm apart, and holding is the quieter of the two.** A fixed reference
contributes no noise to the ratio where a freshly measured one does, so
tracking carries both channels' noise — that part held in three runs out of
three. The difference between the means did not: two sequential blocks gave
−10.4 ppm on one attempt and +2.0 ppm on the next, because the sensor and R27
drift by more between blocks than the two modes differ. A
tracked–held–tracked run, which cancels the linear drift, puts it at
−3.1 ppm against 1.2 ppm of drift across the run. Treat it as "agrees to a
few ppm", not as a bias with a sign.

Holding is also about 2× faster: a genuinely new value every 84.5 ms against
184 ms, though call latency is about 10.5 ms either way because a reading
takes whatever has already landed.

So this is not "fast versus accurate". The real question the limit asks is
**how much sensor movement are you willing to have in your denominator**, and
that makes it a principled setting rather than a gamble: on a slow sweep a
short limit costs a fraction of the headline figure, because the sensor moves
only a fraction of that swing within it. The default of 0 is right because it
is the only value that needs no knowledge of your sweep rate — not because
raising it is wrong.

What it is never, on this brick, is the large speed win it is on the diode
readout: about 2× here against 17× there.

It is a **maximum age** rather than a period because nothing runs in the
background. The limit is checked where a reading needs the reference, so it
bounds how stale the denominator can be rather than scheduling anything. It
replaced a mode plus an interval, which were never independent — the interval
did nothing while every reading measured the reference afresh.

## Averaging

```python
bridge.set_averaging(10)   # about 3.2 s per reading at the default age limit
```

**Both halves of the ratio are averaged**, which matters: they contribute
comparable noise, so averaging the sensor alone would barely help. Each
sample above the first has to be a genuinely new conversion, hence the
seconds.

Averaging is the only noise control this brick offers. Unlike the diode
readout it has no `set_data_rate()`: the AD7195's filter is fixed at the
firmware's setting, chosen because slower is quieter and nothing here needs
the throughput.

## Gain

```python
bridge._get_gain()     # 128 — both underscored
bridge._set_gain(64)
```

**Both are underscored because there is no reason to turn the gain down**:
128 is the most gain the AD7195 has, and this bridge's signal is small enough
to want all of it. Lowering it costs resolution and buys nothing you would
ask for, so the only honest use is chasing a problem — proving a reading is
not an input-range artefact, say. Changing it also triggers a recalibration,
hence the long timeout.

Reading it back is underscored for the same reason: since nothing you would
do on purpose moves it off 128, the answer only tells you something while you
are chasing that problem. `reset()` puts it back to 128 regardless.

## Calibration

```python
bridge.set_calibration(sense_resistor=47015.2,   # R27, nominal 47 k
                       excitation_offsets={'1': 0.0},
                       notes='from a 2699.3 ohm reference')
```

`sense_resistor` is the one that matters: the reading is a ratio against R27,
so its true value scales every answer. `excitation_offsets` corrects a zero
per excitation.

### Calibrating it yourself

Usually one constant: R27, the resistor every reading is a ratio against.
Its 0.1% tolerance is most of an uncalibrated board's error -- the bring-up
board read 0.035% low -- so this is the step that pays.

**You need one precision resistor** with a known value good to 0.01% or
better, small enough for excitation 1, so under 55.7 kΩ. 10 kΩ is a common
value and gives plenty of signal. A short piece of wire is needed for the optional zero.

Wire the resistor four-wire, the same way as a sensor: pins 1 (+I) and
2 (+V) to one lead, pins 3 (-V) and 4 (-I) to the other, each pair joined
as close to the resistor body as you can. That keeps the resistance of the
leads out of the answer.

Start from nominal values, and average so each reading is quieter:

```python
bridge.erase_calibration()
bridge.set_averaging(10)                 # about 3 s a reading
```

**1. Zero (optional).** Join all four pins of J11 at one point with the
wire, and read each excitation you use:

```python
offsets = {}
for n in (1, 2, 3, 4):
    bridge.set_excitation(n)
    offsets[str(n)] = bridge.get_resistance()   # should be close to 0 ohm
```

The AC excitation exists to cancel exactly this, so expect each to be no
bigger than the scatter between repeated readings. Store them only if they
are clearly bigger than that, and store every excitation in one call: a new
`excitation_offsets` replaces the old one whole rather than adding to it.

```python
bridge.set_calibration(excitation_offsets=offsets)
```

**2. R27.** Swap the wire for the precision resistor.

```python
bridge.set_excitation(1)
R_known = 10000.12                       # ohms, from its certificate
R_read = bridge.get_resistance()         # e.g. 9996.887
bridge.set_calibration(sense_resistor=47000 * R_known / R_read)
bridge.get_resistance()                  # should now read R_known
```

One constant serves every excitation, since all four agree within 37 ppm,
so calibrating at excitation 1 calibrates the lot. Do the zero first if you
do it at all: R27 is worked out from a reading the zero would change.

Finally put averaging back, and look at what was stored:

```python
bridge.set_averaging(1)
bridge.get_calibration()
```

## `reset()`

```python
bridge.reset()   # excitation 4, gain 128, no averaging, reference measured
```

The excitation going back to 4 is the part to remember. It **cannot** take a
sensor out of range, since excitation 4 has the highest ceiling at 1.66 M —
what it costs is resolution, about 865 ppm against 33 ppm at excitation 1. So
after a reset, set the excitation again for a small sensor or your readings
get noisy rather than wrong.

Calibration survives, restored from the brick's own EEPROM exactly as at
boot, and the brick stays identified — this is not a factory reset. It also
re-runs the brick's startup, which checks the SPI path answers and runs an
internal zero-scale calibration, so it is the call that tells you the brick
still works: it raises if the chip does not respond.
