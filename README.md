# brick-instruments

Host drivers for the Brick modular instrument system: a Brick00 mainframe
holding up to four daughter bricks, all behind one USB serial port.

Published as `brick-instruments`, imported as `brick`.

```bash
pip install brick-instruments
```

## Using it

Each Brick consists of a single "mainframe" with 4 "slots."  The slots can be populated with the various instruments: voltage sources, resistance bridges, etc.

```python
from brick import Brick

brick = Brick()                          # the only mainframe connected
brick.slots
# {1: DiodeReadout(slot=1), 2: ACResistanceBridge(slot=2),
#  3: VoltageSource(slot=3), 4: None}

voltage_source = brick.slots[3]
voltage_source.set_voltage(0.47)         # set the voltage
voltage_source.set_output(True)          # close the relay to enable output
voltage_source.get_calibration()         # check the calibration constants

diode_readout = brick.slots[1]
diode_readout.get_voltage()              # a diode's forward voltage

ac_resistance_bridge =  brick.slots[2]
ac_resistance_bridge.get_resistance()    # a thermometer, 4-wire AC excited

brick.reset()
brick.close()                            # or use Brick(...) as a context manager
```


## Finding the right mainframe

If only a single Brick is connected via USB, `Brick()` will auomatically connect
to it.  

```python
from brick import Brick
brick = Brick()
voltage_source = brick.slots[3]
...
```

With more than one Brick connected it will raise an error -- in that case,
use `find_bricks()` to list them or choose the brick you want by name or serial number.

```python
from brick import Brick, find_bricks

find_bricks()
# [{'port': '/dev/cu.usbmodem2101', 'serial_number': 'E46550789F0E4A26',
#   'name': 'flaming-spoon', 'manufacturer': 'brick-mainframe'},
#  {'port': '/dev/cu.usbmodem2101', 'serial_number': 'E4655078D7F42DB2',
#   'name': 'willful-bond', 'manufacturer': 'brick-mainframe'},]

brick = Brick(name='flaming-spoon')
```

## A guided tour

[`example_script.py`](example_script.py) is every call in the package with
the values it returned, flat, in the order you would meet them. 

## A brand-new brick

Before its first use, a Brick instrument (voltage source, diode readout, etc)
must be given an identity ("provisioned"). This is done by writing to the 
slot's EEPROM. Note this should only ever need to happen once:

```python
>>> brick.slots[4]
Unprovisioned(slot=4) -- provision it: brick.provision_slot(4, <type>), from brick.types()
>>> brick.types()
('VoltageSource', 'DiodeReadout', 'ACResistanceBridge')
>>> brick.provision_slot(4, 'DiodeReadout')
DiodeReadout(slot=4)
```

## Calibration

Optional calibration constants live in each brick instrument's own EEPROM,
so if you, for example, move a voltage source from one brick mainframe
to another one, they will show up in the new mainframe automatically.

```python
bridge = brick.slots[2]
bridge.set_calibration(sense_resistor=47015.2,
                       notes='against a 27 kohm reference')
bridge.get_calibration()
# {'calibration': {'sense_resistor': 47015.2},
#  'date': 20261117, 'notes': 'against a 27 kohm reference'}
```

| Brick | Constants | To calibrate it you need |
| --- | --- | --- |
| `DiodeReadout` | `sense_resistor`, `vref`, `voltage_offset`, `current_offset` | a wire and a ~100 kΩ precision resistor; a 6½-digit meter for absolute voltage |
| `ACResistanceBridge` | `sense_resistor`, `excitation_offsets` | a precision resistor under 55.7 kΩ |
| `VoltageSource` | `gain`, `offset` | a 6½-digit meter |

Each board's doc has a step-by-step procedure under **Calibrating it
yourself**, written to be followed without knowing the circuit: what to
connect, what to type, the arithmetic, and a check that catches a bad
reading before it is stored.

All optional: an uncalibrated brick falls back to nominal values, so a new
board works before it has ever been calibrated.

## The boards, in depth

[`example_script.py`](example_script.py) lists all available commands.
Further detail can be found in `docs/`, one file per board:

| | |
| --- | --- |
| [Brick00-Mainframe](docs/Brick00-Mainframe.md) | addressing a board, naming, slots, the ID EEPROMs, startup |
| [Brick02-DiodeReadout](docs/Brick02-DiodeReadout.md) | the excitation current and what holding it costs, stale readings, status words |
| [Brick03-ACResistanceBridge](docs/Brick03-ACResistanceBridge.md) | excitations, the bridge ratio, what holding the reference costs |
| [Brick01-VoltageSource](docs/Brick01-VoltageSource.md) | the DAC register versus the BNC, the relay ordering |

## Potential hardware gotchas

**ADC brick instruments return a cached sample.** They convert continuously,
and asking for a reading returns you the latest one, so asking for a reading
twice in a row can possibly give you the same sample twice. 
`read()` reports the age of the reading on both bricks.

**The voltage source's `get_voltage()` reads the DAC register, not actual output voltage.**
It tells you what the DAC was told, not what the output is doing, and it
reads the same whether the relay is open or closed.

## Where things live

```
src/brick/
  mainframe.py    Brick: the connection, slot discovery, slot-level operations
  eeprom.py       record layout, CRC32, chunked access
  modules/        one file per brick type, plus the placeholders
```

The dividing line, which decides where any new method goes:

> **`Brick` owns the slot. The module owns its own behaviour.**

Initialising a blank brick, erasing a record and dumping raw bytes are
type-independent and have to work where no module object exists yet, so they
are on `Brick`. Measurement and calibration need to know which brick they
are talking to, so they are on the module.

`modules/__init__.py` holds the only map from a firmware type name to a
class, and is the only file a new board needs added to.

## Firmware

This package talks to the Rev1 firmware in the same repository
(`Brick/brick-code`). `eeprom.py` mirrors the firmware's record layout; the
copy is kept honest by having the board compute the CRC over what actually
landed and comparing it against the host's, so a divergence fails at write
time instead of corrupting a record.

## Renamed in 0.10.0

The boards were given canonical names, and the package follows: one name
for the board, the type it stores in its EEPROM, and the class.

| 0.9.x | 0.10.0 |
| --- | --- |
| `IsolatedVoltageSource` | `VoltageSource` |
| type `'VoltageSource04'` | `'VoltageSource'` |
| type `'ACResistance'` | `'ACResistanceBridge'` |

0.10.0 needs the firmware of the same date. A voltage source or bridge
provisioned earlier shows as `UnknownType` until it is given its new type
name once, with `brick.provision_slot(n, 'VoltageSource')` or
`brick.provision_slot(n, 'ACResistanceBridge')`; calibration is untouched.
Diode readouts need nothing.

## License

Copyright (C) 2026 Adam McCaughan.

This program is free software: you can redistribute it and/or modify it
under the terms of the GNU General Public License as published by the Free
Software Foundation, either version 3 of the License, or (at your option)
any later version. It is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See [LICENSE](LICENSE)
for the full text.
