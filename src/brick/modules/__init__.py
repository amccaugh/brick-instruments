"""The brick types this package has classes for, and how a slot becomes one.

MODULE_CLASSES is the only place a firmware type name meets a Python class,
so it is the only file a future board needs added to. The two names are the
same on purpose, and the same again as the board's own: a Brick01-VoltageSource
stores 'VoltageSource' in its EEPROM and arrives as a VoltageSource object.
"""

from .acresistancebridge import ACResistanceBridge
from .base import BrickModule
from .diodereadout import DiodeReadout
from .voltagesource import VoltageSource
from .unprovisioned import UnknownType, Unprovisioned

__all__ = ['MODULE_CLASSES', 'BrickModule', 'DiodeReadout',
           'ACResistanceBridge', 'VoltageSource', 'Unprovisioned',
           'UnknownType', 'build_module']

#: Firmware type name (as stored in the brick's ID EEPROM) -> class.
MODULE_CLASSES = {
    DiodeReadout.FIRMWARE_TYPE: DiodeReadout,
    ACResistanceBridge.FIRMWARE_TYPE: ACResistanceBridge,
    VoltageSource.FIRMWARE_TYPE: VoltageSource,
}


def build_module(brick, slot, info):
    """Turn one slot's info dict from SLOTS:INFO? into an object.

    Returns None for an empty slot, a module for a working brick, and a
    placeholder for the two states in between -- a brick that has never
    been given an identity, and one identifying as something this package
    has no class for. Collapsing those into None would hide the state a
    brand-new board is always in.
    """
    state = info.get('state', 'empty')
    if state == 'empty':
        return None
    if state == 'unprovisioned':
        return Unprovisioned(brick, slot, info)
    if state == 'ready':
        module_class = MODULE_CLASSES.get(info.get('type'))
        if module_class is None:
            # The brick is fine and this package is behind it.
            return UnknownType(brick, slot, info)
        return module_class(brick, slot)
    # 'unknown-type' (the firmware has no driver either) and 'error' (the
    # driver would not construct). Both leave something plugged in that
    # cannot be measured with, and info['error'] says why.
    return UnknownType(brick, slot, info)
