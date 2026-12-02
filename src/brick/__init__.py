"""Host drivers for the Brick modular instrument system.

One mainframe owns one serial port and hands you an object per slot:

    >>> from brick import Brick
    >>> brick = Brick('/dev/cu.usbmodem101')
    >>> brick.slots
    {1: DiodeReadout(slot=1), 2: ACResistanceBridge(slot=2),
     3: VoltageSource(slot=3), 4: None}

    >>> vs = brick.slots[3]
    >>> vs.set_voltage(0.47)
    >>> vs.set_output(True)
    >>> vs.get_calibration()

Everything a brick offers is a method, including the facts that never
change -- ``vs.slot()``, ``vs.type()`` -- so there is one way to call
anything and nothing invites an assignment that would silently do nothing.
``brick.slots`` is the one attribute, because it is what you index, and it
is read-only.

A factory-fresh brick has a blank ID EEPROM, so it arrives as a placeholder
that says what to do:

    >>> brick.slots[4]
    Unprovisioned(slot=4) -- provision it: brick.provision_slot(4, <type>), from brick.types()
    >>> brick.provision_slot(4, 'DiodeReadout')
    DiodeReadout(slot=4)

Published as ``brick-instruments``, imported as ``brick``.
"""

from .errors import BrickError, EepromError, SlotError
from .mainframe import Brick, Connection, _find_port, find_bricks
from .modules import (ACResistanceBridge, BrickModule, DiodeReadout,
                      VoltageSource, UnknownType, Unprovisioned)

__version__ = '0.10.0'

__all__ = [
    'Brick', 'Connection', 'find_bricks',
    'BrickModule', 'DiodeReadout', 'ACResistanceBridge',
    'VoltageSource', 'Unprovisioned', 'UnknownType',
    'BrickError', 'EepromError', 'SlotError',
    '__version__',
]
