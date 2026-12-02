# Brick00-Mainframe

The board the bricks plug into. It owns the USB connection, the slot bus and
the ID EEPROMs, so everything a brick does passes through it.

`example_script.py` shows every call. This explains the ones with a reason
behind them.

## Addressing a board

```python
brick = Brick()                                  # the only one connected
brick = Brick(serial_number='E46550789F0E4A26')  # a specific board
brick = Brick(name='flaming-spoon')              # the same, by label
brick = Brick('/dev/cu.usbmodem2101')            # a specific port
```

**Prefer the serial number in a script that has to find the same board
twice.** The port name changes whenever the board re-enumerates — it moved
from `usbmodem101` to `usbmodem2101` partway through writing the example
script — while the serial number belongs to the board. It is also exactly
`brick.uid()`, so read it once from the mainframe and you can address it for
ever.

It is the QSPI flash chip's 64-bit ID, which is what CircuitPython puts in
the USB serial descriptor. One consequence worth knowing: the ID belongs to
the flash chip rather than the silicon, so replacing the flash changes it.

A name is the friendlier handle, but it is assigned by hand, so two boards
can end up sharing one. `Brick(name=...)` reports that rather than picking.

### `_find_port()`

Underscored because it is almost never what you want. `Brick()` takes the
same `serial_number` and `name` arguments, resolves the board itself and
raises the same errors, so it has already done this for you.

What is left for it is the narrow case of deciding which board you mean
*without* opening the port — a pre-flight check, or a port to hand to
something outside this package. That matters only because opening is not
free: the connection takes the port exclusively and waits out a settle.

Prefer it to `find_bricks()[0]['port']`, which is the same thing minus the
part that matters: with two mainframes attached, that silently picks one.

## Naming a board

A name is a label you can address the board by, easier to keep in your head
than `E46550789F0E4A26`.

It lives in the RP2040's NVM — 4096 bytes of internal flash that survive a
power cycle — so it travels with the board rather than with this computer,
and there is no file to edit per board and nothing for a deploy to
overwrite. `boot.py` copies it into the USB product string, which is how the
host reads it without opening the port.

`brick.name()` reads it back from NVM, so that is the live value.
`find_bricks()['name']` is the enumerated one, which is the name as of the
last reset.

```python
brick._set_name('flaming-spoon')   # letters, digits, - and _; max 32 chars
brick._clear_name()                # back to unnamed
brick.hard_reset()                 # makes the new name visible to the host
```

**Setting a name is underscored on purpose.** Name a board once, when it
goes on the bench, and leave it. Every script and saved dataset that says
`flaming-spoon` means the board that had the name at the time, and renaming
breaks all of them silently, because a name is only ever a label. Nothing
stops you and nothing warns you. `_clear_name()` is underscored for the same
reason: it is a rename, to nothing.

Both only reach the USB product string on the next reset, because that
descriptor is built in `boot.py` before USB comes up. Until then
`find_bricks()` keeps reporting the old name, so a script about to look the
board up by name wants `hard_reset()` first.

The host has no USB path to the NVM. The only way to ask the board directly
is over the data CDC, which would mean opening a serial port before you know
which board you have — which is the whole reason the name is mirrored into
the descriptor.

## Slots

```python
brick.slots           # {1: DiodeReadout(slot=1), ..., 4: None}
brick.rescan_slots()  # re-enumerate after swapping a brick
```

Every slot sits behind its own bus switch and only one is enabled at a time,
because every brick's isolator drives MISO continuously and two enabled
slots would fight. Every brick's ID EEPROM is also at the same I²C address,
so two enabled slots would answer at once. The driver handles this; it
matters only if you are reading the firmware.

`brick._scan_i2c(1)` is a bus diagnostic. On a healthy brick the answer is
always just its EEPROM, `['0x50']`.

## A brand-new brick

A brick with a blank ID EEPROM arrives as a placeholder rather than `None`,
because otherwise it would look identical to an empty slot:

```python
brick.slots[4]                 # Unprovisioned(slot=4)
brick.slots[4].usable()        # False
brick.slots[4].get_voltage()   # SlotError: slot 4 has nothing usable in it
brick.provision_slot(4, 'DiodeReadout')
# DiodeReadout(slot=4)
```

`brick.types()` lists the types this firmware has drivers for. Only the type
is stored: a revision belongs on the silkscreen, where it cannot disagree with
the board it is printed on.

A brick naming a type this package has no class for comes back as
`UnknownType(slot=4, found='Brick42')` instead, and `found()` hands that
type back. If the stored type is simply wrong, `brick.provision_slot()`
rewrites it. The distinction is the point: an empty slot, a blank brick and
an unrecognised brick are three different problems, and `SLOTS?` on the
firmware reports which.

## The ID EEPROMs

Each brick carries an 8 KB EEPROM holding an identity record and an optional
calibration record. `set_calibration()` and `erase_calibration()` on a brick
are the way to write one, and the only way that also makes the brick re-read
what was written — a raw write leaves the board measuring with the values it
cached at startup, which is the kind of mistake that does not look like one.

The mainframe's raw record access is therefore underscored:
`_read_eeprom()`, `_eeprom_json()`, `_eeprom_frame()`, `_eeprom_records()`,
`_dump_eeprom()`, `_read_json()`, `_eeprom_text()`, `_write_json()`,
`_write_eeprom()`, `_erase_record()` and `_erase_all()`. They are for
repairing a record or proving the layout, not for using an instrument.

Records carry a CRC, unlike the board name in NVM, because a flipped bit in
a calibration constant quietly produces wrong measurements where a corrupted
name is nonsense you can see.

`_erase_all()` blanks all 8 KB and takes about 2 s. It drops the identity
too, so the slot goes unprovisioned.

## Resetting

```python
brick.reset()       # reset every brick and re-enumerate, ~5 s
brick.hard_reset()  # full RP2040 reset; the USB port disappears
```

`reset()` reloads the mainframe's firmware, which re-initialises every brick
and resets any boards stacked under it, then waits for it to answer again.
A reload keeps USB up, so the same connection carries on afterwards.

`hard_reset()` drops the USB connection, so reopen it afterwards. It is what
you need after changing the board name or the `DEBUG` setting, since both are
read in `boot.py`, which an autoreload does not re-run.

## Startup

The board takes about 3.6 s from reset to answering, of which roughly 2.5 s
is CircuitPython compiling its own source from flash. The rest is the brick
rails settling — the Brick02 and Brick03 run an LT3042 with a slow start —
and reading each slot's ID EEPROM.

Measured from `*HARDRESET` to a host-visible answer it looks closer to 8 s,
but that includes USB re-enumeration and CircuitPython's own boot, neither of
which the firmware can do anything about.

## Exceptions

```python
from brick import BrickError, EepromError, SlotError
```

| | |
| --- | --- |
| `BrickError` | a command failed, or the board said something unexpected |
| `EepromError` | a record could not be read or written (subclasses `BrickError`) |
| `SlotError` | the slot holds nothing usable (subclasses `BrickError`) |
