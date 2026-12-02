# Brick01-VoltageSource

An isolated voltage source: an 18-bit AD5781 DAC behind a PhotoMOS relay,
good for ±10 V. The isolation means its ground floats with respect to the
mainframe's, so it can drive a load that is referenced somewhere else.

`example_script.py` shows every call. This explains the ones with a reason
behind them.

## The DAC register is not the BNC

```python
vs.set_voltage(0.47)   # sets the DAC; the relay is still open
vs.get_voltage()       # 0.470009 — what the DAC was told
vs.set_output(True)    # now live on the BNC
vs.get_output()        # True
```

**`get_voltage()` reads the AD5781's own register, not a measurement of the
output.** It tells you what the DAC was told rather than what the BNC is
doing, and it reads the same whether the relay is open or closed. There is no
readback of the actual output on this board; if you need to know what the load
sees, measure it.

Those are two separate controls on purpose: setting a voltage does not connect
it. You can bring the DAC to where you want it and *then* connect, which is
the order that avoids a step on the output.

An 18-bit DAC over ±10 V resolves about 76 µV, so 0 V reads back as 3.8e-05
rather than exactly zero. That is half an LSB, not an offset: the end codes
land exactly on ±10 V, which puts 0 V midway between two codes.

Out of range is an error rather than a clamp:

```python
vs.set_voltage(12.0)   # BrickError: must be between -10.0 and 10.0
```

## `reset()`

```python
vs.reset()   # 'Reset complete -- relay open, output at 0 V'
```

Opens the relay, **then** takes the output to 0 V. The order is the safety
property: the BNC is disconnected before the DAC register changes underneath
it, so whatever is downstream never sees the output move while connected.

This brick has no rate, averaging or excitation to put back — its state *is*
the output — so it is the call to reach for when you have lost track of what
the source is driving.

It gets there by re-running the brick's startup, as `reset()` does on every
brick, so it also reloads calibration and proves the SPI path by writing a
probe code to the DAC and reading it back. That probe is what lets it fail:
every other step is write-only, so without it a missing or dead brick would
reset without complaint. It is safe on a live bench because the relay opens
first and stays open until the DAC is at 0 V, so the BNC never sees the probe
code or the DAC's power-on state.

## Calibration

```python
vs.set_calibration(gain=1.01, offset=1e-6, notes='against a 3458A')
```

| | |
| --- | --- |
| `gain` | multiplies the requested voltage (nominal 1.0) |
| `offset` | added to it, in volts (nominal 0.0) |

Both optional. An 18-bit DAC resolves one part in 262144, about 5.5 digits,
so single-precision floats are comfortably enough here.

### Calibrating it yourself

Three readings on a meter, then two lines of arithmetic.

**You need a bench multimeter with at least 6½ digits.** A handheld meter
will usually make the source worse, not better: uncalibrated it already
agrees with a meter to about 150 ppm (1.5 mV at 10 V), and a typical
handheld is good only to 0.05% plus a few counts, roughly 7 mV at 10 V.

1. Start from nominal values, with the meter on the BNC and nothing else
   connected:

   ```python
   vs.erase_calibration()   # gain 1, offset 0
   vs.set_voltage(0)
   vs.set_output(True)
   ```

2. Set three voltages, let the meter settle at each, and write down what it
   reads:

   ```python
   vs.set_voltage(-10)      # meter reading -> M_neg
   vs.set_voltage(0)        # meter reading -> M_zero
   vs.set_voltage(10)       # meter reading -> M_pos
   ```

3. Work out the two constants:

   ```python
   M_neg, M_zero, M_pos = -9.9987, 0.0003, 9.9993   # your meter readings

   slope = (M_pos - M_neg) / 20             # volts out per volt asked for
   zero = (M_neg + M_zero + M_pos) / 3      # volts out when 0 V is asked for
   gain = 1 / slope                         # 1.00010001
   offset = -zero / slope                   # -0.00030003
   ```

   **Check before storing:** `M_zero` should equal `(M_pos + M_neg) / 2` to
   within a digit or two of the meter. If it does not, the three points are
   not on a straight line -- usually the meter changed range between
   readings, the BNC is loose, or something else is loading the output --
   and the constants would be wrong. Fix that and measure again.

4. Store the constants, check one point you did not calibrate on, and make
   the output safe:

   ```python
   vs.set_calibration(gain=gain, offset=offset,
                      notes='3-point, Keysight 34465A s/n MY12345678')
   vs.set_voltage(5)        # the meter should now read 5.0000
   vs.reset()               # relay open, then 0 V
   ```

Why it works: the brick tells the DAC `requested x gain + offset`, and the
output was measured to be `slope x that + zero`, so these two values make
the output equal what was requested. Three points rather than two make the
offset an average of all three, and the middle one is what lets step 3
catch a bad reading.

One consequence worth knowing: if the measured slope is below 1, the
calibrated source cannot quite reach one end of its range. With the numbers
above, 10 V needs 10.0007 V from the DAC, which it cannot give, so asking
for 10 V delivers about 9.9993 V. That is the board's real span, not a
fault, and it costs only the last millivolt.
