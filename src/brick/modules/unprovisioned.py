"""Placeholders for a slot that holds a brick you cannot use yet.

An empty slot is simply ``None`` in ``brick.slots``. These two are for
cases where something *is* plugged in but there is no instrument to hand
back, and they exist because collapsing them into ``None`` would hide the
one state a brand-new board is always in:

    Unprovisioned   its ID EEPROM is blank, so the mainframe cannot know
                    what the board is.
    UnknownType     the EEPROM names a type this firmware has no driver
                    for, so the brick is fine and the firmware is old.

Neither has a method to fix it: brick.provision_slot(n, <type>) is the one
way to give a slot a type, so there is only one call to find, and both
reprs name it with the slot filled in.

Both answer ``usable()`` with False, which is how a script tells them from
a brick it can measure with, while ``slots`` still hands them over to be
looked at.
"""

from ..errors import SlotError

__all__ = ['Unprovisioned', 'UnknownType']


class SlotPlaceholder:
    """Common behaviour: identify the slot, refuse to be measured with."""

    def __init__(self, brick, slot, info=None):
        self._brick = brick
        self._slot = slot
        self._info = info or {}

    def usable(self):
        """False: there is no instrument here to measure with."""
        return False

    def slot(self):
        """Which slot of the mainframe this is, 1 to 4."""
        return self._slot

    def error(self):
        """Whatever the firmware said about this slot, if anything."""
        return self._info.get('error')

    def __getattr__(self, name):
        """Explain the slot rather than raise a bare AttributeError.

        ``brick.slots[4].get_voltage()`` is a natural thing to try, and
        'Unprovisioned has no attribute get_voltage' says nothing about
        why. This says what the slot is and what to do about it.
        """
        if name.startswith('_'):          # let dunder lookups fail normally
            raise AttributeError(name)
        raise SlotError(f'slot {self._slot} has nothing usable in it, so '
                        f'there is no {name}(). {self!r}')


class Unprovisioned(SlotPlaceholder):
    """A brick whose ID EEPROM has never been written."""

    def __repr__(self):
        # The call in full, slot filled in, so it can be typed as read.
        return (f'Unprovisioned(slot={self._slot}) -- provision it: '
                f'brick.provision_slot({self._slot}, <type>), '
                f'from brick.types()')



class UnknownType(SlotPlaceholder):
    """A brick identifying as a type this firmware has no driver for."""

    def found(self):
        """The type the EEPROM names, which this package cannot drive."""
        return self._info.get('type')

    def __repr__(self):
        return (f'UnknownType(slot={self._slot}, '
                f'found={self.found()!r}) -- '
                'this package has no class for that type; if the stored '
                f'type is wrong, brick.provision_slot({self._slot}, <type>) '
                'rewrites it')
