"""Every call the brick package offers, with the values it returned here.

Flat on purpose: read it top to bottom, or step through it a cell at a time
with the `# %%` markers. Taken on a mainframe with a Brick02 in slot 1, a
Brick03 in slot 2, a Brick01 in slot 3 and slot 4 empty.

This is a list of calls, not an explanation of them. Where a call has a
reason behind it worth knowing -- and a few of them really do -- the reason
is in docs/, one file per board:

    docs/Brick00-Mainframe.md           addressing, naming, slots, EEPROMs
    docs/Brick01-VoltageSource.md       the DAC register vs the BNC
    docs/Brick02-DiodeReadout.md        the excitation current, staleness
    docs/Brick03-ACResistanceBridge.md  excitations, the reference, the ratio

It runs as-is. Lines that would write an EEPROM, reset the board or drop the
USB connection are commented out.
"""

# %% ------------------------------------------------------------- connecting
from brick import Brick, find_bricks

find_bricks()                      # every mainframe on this machine
# [{'port': '/dev/cu.usbmodem2101', 'serial_number': 'E46550789F0E4A26',
#   'name': 'flaming-spoon', 'manufacturer': 'brick-mainframe'}]

brick = Brick()                    # if only one is connected
# brick = Brick(serial_number='E46550789F0E4A26')    # a specific board
# brick = Brick(name='flaming-spoon')                # the same, by label
# brick = Brick('/dev/cu.usbmodem2101')              # a specific port
# brick = Brick(timeout=30)                          # default is 5 s

brick.identify()                   # 'Brick00-Mainframe Rev1 by Adam
                                   # McCaughan, firmware 3.0.0 (Nov 2026),
                                   # uid E46550789F0E4A26'
brick.uid()                        # 'E46550789F0E4A26' -- also the USB serial
brick.status()                     # {'VDC': 1.015, '+5V': 4.807,
                                   #  'source': 'USB', '5V_ok': True}
brick.free_memory()                # 77328 -- bytes free on the RP2040
brick.types()                      # ('VoltageSource', 'DiodeReadout',
                                   #  'ACResistanceBridge')
brick.list_children()              # {0: 'E46550789F0E4A26'} -- every
                                   # stacked board's uid by position
brick.name()                       # 'flaming-spoon', or None if unnamed
brick.debug()                      # False
# brick.debug(True)                # console output; needs a hard reset

# These operations need a restart to take effect
# brick._set_name('flaming-spoon') # letters, digits, - and _; max 32 chars
# brick._clear_name()              # back to unnamed


# %% ----------------------------------------------------------------- slots
brick.slots
# {1: DiodeReadout(slot=1), 2: ACResistanceBridge(slot=2),
#  3: VoltageSource(slot=3), 4: None}

brick.slots[4]                     # None -- nothing plugged in
brick.rescan_slots()               # re-enumerate after swapping a brick
brick._scan_i2c(1)                 # ['0x50'] -- bus diagnostic; a healthy
                                   # brick answers only at its EEPROM


# %% ------------------------------------------- slot 1: Brick02 diode readout
# docs/Brick02-DiodeReadout.md
diode = brick.slots[1]

diode.identify()                   # 'Brick02-DiodeReadout in slot 1, ...'
diode.type()                       # 'DiodeReadout'
diode.slot()                       # 1
diode.usable()                     # True -- False on a placeholder

diode.read()                       # {'voltage': 2.49999905, 'current': 6.37e-10,
                                   #  'resistance': 3.93e+09, 'status': 'open',
                                   #  'current_age': None}
# read() beats the three getters: one round trip, one pair of codes, and
# 'status' -- check that first -- is not available any other way.
diode.get_voltage()                # 2.499999      volts across the sensor
diode.get_current()                # 4.101e-10     the excitation measured
diode.get_resistance()             # 6.096e+09     voltage / current

diode.get_continuous()             # True -- a reading takes the conversion
                                   # that already finished, 8 ms not 83
# diode.set_continuous(False)      # back to start-a-conversion-and-wait

diode.get_current_max_age()        # 0.0 -- the oldest current a reading may
                                   # divide by. 0 measures it every time
diode.measure_current()            # 6.366e-10   measure it right now
diode.get_held_current()           # {'current': None, 'age': None,
                                   #  'max_age': 0}  all None at max_age 0
# Raising it is 17x faster but slightly less accurate
# diode.set_current_max_age(60)    # a stored current up to 60 s old will do
# diode.set_current_max_age(None)  # never re-measure it
# diode.set_current_max_age(0)     # back to the default

diode.get_averaging()              # 1
diode.set_averaging(10)            # 10 -- quieter, proportionally slower
diode.set_averaging(1)             # 1 -- put it back
diode.get_data_rate()              # 20 SPS -- also how stale a reading can be
diode.set_data_rate(20)            # 20

diode.self_test()
# {'tests_pass': True, 'failures': [],
#  '5v_supply_voltage': 5.00905, '2.5v_reference_voltage': 2.50035,
#  'offset_code': 43, 'registers_match': True, 'spi_mode': 1, ...}
diode.self_test()['tests_pass']    # True
diode.self_test()['failures']      # [] when it passes, the reasons when not

diode._codes()                     # {'voltage_code': 8388606, 'current_code': -170}
diode._offset_code()               # 42    shorted-input reading
diode._adc_registers()             # '31 04 50 00'  byte 1 bit 2 = CM
diode._read_eeprom()               # {'valid': True, 'type': 'DiodeReadout', ...}

diode.get_calibration()            # {'calibration': {}, 'date': None, 'notes': ''}
# diode.set_calibration(sense_resistor=125043.70129,   # R7, nominal 125 k
#                       vref=2.50035,
#                       voltage_offset=-1.6687e-05,
#                       current_offset=0.0,
#                       notes='against a 3458A')
# diode.erase_calibration()        # back to nominal values
# diode._restart()                 # re-run startup, keeping settings; a
                                   # diagnostic -- reset() is the usual call

diode.reset()                      # every setting back to its default
diode.get_current_max_age()        # 0.0, whatever it was before


# %% --------------------------------- slot 2: Brick03 AC resistance bridge
# docs/Brick03-ACResistanceBridge.md
bridge = brick.slots[2]

bridge.get_resistance()            # 2698.389   ohms
bridge.read()                      # {'resistance': 2698.61, 'excitation': 4,
                                   #  'samples': 1, 'continuous': True,
                                   #  'sensor': 0.118, 'current': 0.013}
# 'sensor' and 'current' are the AGE in seconds of each half of the ratio.

bridge.get_excitation()            # 4 at boot -- the least current, the
                                   # safe state for an unknown sensor
bridge.set_excitation(1)           # 1 -- most current, up to 55.7 k
bridge.list_excitations()          # the current each one drives, and the
                                   # largest sensor it can still read:
# {1: {'excitation_current_amps': 5.28e-07,
#      'max_measurable_resistance_ohms': 55700},
#  2: {'excitation_current_amps': 1.77e-07,
#      'max_measurable_resistance_ohms': 166000},
#  3: {'excitation_current_amps': 5.31e-08,
#      'max_measurable_resistance_ohms': 554000},
#  4: {'excitation_current_amps': 1.77e-08,
#      'max_measurable_resistance_ohms': 1660000}}

bridge.get_averaging()             # 1
bridge.set_averaging(10)           # 10 -- ~3.2 s a reading; averages BOTH halves
bridge.set_averaging(1)            # 1

bridge.get_reference_max_age()     # 0.0 -- every reading divides by a fresh
                                   # reference, so the ratio is exact
bridge.get_reference()             # {'code': None, 'age': None,
                                   #  'max_age': 0}  nothing stored at 0
bridge.measure_reference()         # 5311552.0 -- the newest reference code;
                                   # kept only where max_age allows one
# Raising it is about 2x faster and costs a few ppm on a parked sensor, but
# up to 1692 ppm while the sensor moves. See the doc.
# bridge.set_reference_max_age(60)   # a stored reference up to 60 s old
# bridge.set_reference_max_age(None) # never re-measure it
# bridge.set_reference_max_age(0)    # back to the default

bridge._get_gain()                 # 128 -- also the maximum, and nothing
                                   # you would do on purpose moves it
bridge._chip_id()                  # '0xA6' -- the AD7195
bridge._status_byte()              # '0x80' -- ~RDY in bit 7, the channel in
                                   # bits 3:0, so it changes read to read
bridge._register(1)                # '0x140460'   mode register
bridge._register(2)                # '0xC00317'   config; CH = 03, both
                                   # channels, at max_age 0
bridge._register(3, width=4)       # '0xAE7E9200' data + appended status byte
# bridge._register(1, '0x140460')  # write one
# bridge._calibrate()              # internal zero-scale cal; reset() does it

bridge.get_calibration()           # {'calibration': {}, 'date': None, 'notes': ''}
# bridge.set_calibration(sense_resistor=47015.2,       # R27, nominal 47 k
#                        excitation_offsets={'1': 0.0},
#                        notes='from a 27 kohm reference')

bridge.reset()                     # every setting back, excitation 4 included
bridge.get_excitation()            # 4 -- the noisiest, so set it again
bridge.set_excitation(1)           # back where we were


# %% ------------------------------ slot 3: Brick01 isolated voltage source
# docs/Brick01-VoltageSource.md
vs = brick.slots[3]

vs.set_voltage(0.47)               # sets the DAC; the relay is still open
vs.get_voltage()                   # 0.470009 -- the DAC register, NOT a measurement
vs.set_output(True)                # relay closed, voltage being output
vs.get_output()                    # True
vs.set_output(False)               # relay open, voltage source disconnected

vs.reset()                         # relay open, then 0 V -- in that order
vs.get_output()                    # False
vs.get_voltage()                   # 3.8e-05 -- half an LSB: 0 V falls
                                   # midway between two DAC codes

vs._dac_control_register()         # '001000000000001100010000'
# vs.set_voltage(12.0)             # BrickError: must be between -10.0 and 10.0

vs.get_calibration()               # {'calibration': {}, 'date': None, 'notes': ''}
# vs.set_calibration(gain=1.01, offset=1e-6, notes='against a 3458A')


# %% ---------------------------------------------------- a brand-new brick
# A blank brick arrives as a placeholder, not None, so it cannot be confused
# with an empty slot. See docs/Brick00-Mainframe.md.
#
#   brick.slots[4]                 # Unprovisioned(slot=4)
#   brick.slots[4].usable()        # False
#   brick.slots[4].get_voltage()   # SlotError: nothing usable in slot 4
#   brick.provision_slot(4, 'DiodeReadout')   # -> DiodeReadout(slot=4)
#
# An unrecognised type comes back as UnknownType(slot=4, found='Brick42'),
# whose found() hands that type back and error() whatever the firmware said.


# %% ------------------------------------------------------- the ID EEPROMs
# All underscored: set_calibration() and erase_calibration() on a brick are
# the supported way in, and the only one that also makes the board re-read
# what was written. These are for repairing a record or proving the layout.
brick._read_eeprom(1)              # {'valid': True, 'type': 'DiodeReadout',
                                   #  'error': None}
brick._eeprom_records()            # {'identity': 1008, 'data': 7152}
brick._eeprom_frame(1, 'identity') # {'valid': True, 'length': 24,
                                   #  'payload_crc': 22477690, ...}
brick._eeprom_json(1, 'identity')  # '{"type": "DiodeReadout"}'
brick._dump_eeprom(1, 0, 16)       # b'BRCK\x02\x00\x18\x00...'  raw bytes
brick._read_json(1, 'data')        # (document, frame); document is None with
                                   # no calibration stored
# brick._eeprom_text(1, 'data')    # pretty-printed; raises with no data record
# brick._write_json(1, {'calibration': {'sense_resistor': 125043.70129},
#                       'date': 20261106, 'notes': 'measured'})
# brick._write_eeprom(1, 0x0410, b'raw bytes')
# brick._erase_record(1, 'data')   # drop calibration, keep the identity
# brick._erase_all(1)              # blank all 8 KB, ~2 s; drops the identity


# %% ------------------------------------------------------- resetting, closing
# brick.reset()                    # reset every brick and re-enumerate;
                                   # ~5 s, and the connection survives
# brick.hard_reset()               # full RP2040 reset; the USB port
                                   # disappears, so reopen the connection

brick.close()
# or use it as a context manager instead:
#   with Brick(serial_number='E46550789F0E4A26') as brick:
#       brick.slots[1].get_voltage()


# %% ------------------------------------------------------------- exceptions
# from brick import BrickError, EepromError, SlotError
#
#   BrickError    a command failed, or the board said something unexpected
#   EepromError   a record could not be read or written (subclasses BrickError)
#   SlotError     the slot holds nothing usable (subclasses BrickError)
