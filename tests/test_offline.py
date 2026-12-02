"""Tests that need no hardware, so they can run anywhere.

The most valuable one here is test_record_layout_matches_firmware: the
EEPROM record offsets in this package are a copy of the firmware's, and a
stale copy does not raise, it writes to the wrong place. The firmware lives
in the same repository, so when it is reachable the two are compared
directly; from an installed wheel there is nothing to compare against and
the test skips.
"""

import pathlib
import re

import pytest

from brick import eeprom
from brick.errors import BrickError, EepromError, SlotError
from brick.modules import (ACResistanceBridge, DiodeReadout,
                           VoltageSource, MODULE_CLASSES,
                           UnknownType, Unprovisioned, build_module)

FIRMWARE_EEPROM = (pathlib.Path(__file__).resolve().parents[2]
                   / 'brick-code' / 'mainframe' / 'eeprom.py')


class FakeBrick:
    """Answers queries from a script, and records what it was asked."""

    def __init__(self, replies=None):
        self.replies = dict(replies or {})
        self.asked = []

    def _query(self, command, timeout=None):
        self.asked.append(command)
        for prefix, reply in self.replies.items():
            if command.startswith(prefix):
                return reply
        return 'OK'

    def _query_literal(self, command, timeout=None):
        from brick.mainframe import parse_literal
        return parse_literal(self._query(command, timeout=timeout))

    def _query_slot(self, slot, command, timeout=None):
        return self._query(command, timeout=timeout)

    def _erase_record(self, slot, record):
        self.asked.append(f'ERASE {slot} {record}')


# --------------------------------------------------------------- slot states

def test_empty_slot_is_none():
    assert build_module(None, 1, {'state': 'empty'}) is None


def test_unprovisioned_says_what_to_do():
    module = build_module(None, 2, {'state': 'unprovisioned'})
    assert isinstance(module, Unprovisioned)
    assert module.usable() is False
    # The repr names the one call that fixes it, slot filled in.
    assert 'brick.provision_slot(2, <type>)' in repr(module)
    # And nothing else offers to: one way to give a slot a type.
    with pytest.raises(SlotError):
        module.initialize('DiodeReadout')


def test_nothing_that_restarts_shares_a_name_with_provisioning():
    """provision_slot() writes an EEPROM; nothing public says 'initialize'.

    initialize() used to re-run a brick's startup while initialize_slot()
    overwrote its stored type. reset() now covers the restart, with the
    bare re-run left as the _restart() diagnostic.
    """
    from brick import Brick
    assert hasattr(Brick, 'provision_slot')
    for cls in (Brick, DiodeReadout, ACResistanceBridge,
                VoltageSource):
        assert not [name for name in dir(cls)
                    if 'initiali' in name and not name.startswith('_')], cls
    assert hasattr(DiodeReadout, '_restart')


def test_ready_slot_gets_its_class():
    for firmware_name, module_class in MODULE_CLASSES.items():
        module = build_module(None, 3, {'state': 'ready', 'type': firmware_name})
        assert isinstance(module, module_class)
        assert module.slot() == 3
        assert module.usable() is True


def test_a_type_without_a_class_does_not_crash():
    module = build_module(None, 4, {'state': 'ready', 'type': 'Brick42'})
    assert isinstance(module, UnknownType)
    assert module.found() == 'Brick42'


def test_unknown_type_and_error_states_carry_the_reason():
    for state in ('unknown-type', 'error'):
        module = build_module(None, 1, {'state': state, 'type': 'Brick42',
                                        'error': 'no driver'})
        assert isinstance(module, UnknownType)
        assert module.error() == 'no driver'


# --------------------------------------------------------- calibration keys

def test_each_brick_declares_its_own_constants():
    assert DiodeReadout.CALIBRATION_KEYS == (
        'sense_resistor', 'vref', 'voltage_offset', 'current_offset')
    assert ACResistanceBridge.CALIBRATION_KEYS == (
        'sense_resistor', 'excitation_offsets')
    assert VoltageSource.CALIBRATION_KEYS == ('gain', 'offset')


def test_a_misspelled_constant_is_refused():
    module = VoltageSource(FakeBrick(), 3)
    with pytest.raises(BrickError) as caught:
        module.set_calibration(gian=1.01)          # transposed
    assert 'gian' in str(caught.value)
    assert 'gain' in str(caught.value)             # tells you the real keys


def test_calibration_with_no_constants_is_refused():
    module = DiodeReadout(FakeBrick(), 1)
    with pytest.raises(BrickError):
        module.set_calibration(notes='nothing to store')


def test_a_constant_valid_for_another_brick_is_still_refused():
    """gain belongs to the voltage source, not the bridge."""
    module = ACResistanceBridge(FakeBrick(), 2)
    with pytest.raises(BrickError):
        module.set_calibration(gain=1.01)


def test_erasing_calibration_erases_the_record_and_reloads():
    """It reaches through to the mainframe, so a rename there breaks it.

    Both halves matter: without the reload the record reads back empty
    while the brick goes on measuring with the constants it cached at
    startup.
    """
    brick = FakeBrick()
    module = DiodeReadout(brick, 1)
    module.erase_calibration()
    assert 'ERASE 1 data' in brick.asked
    assert 'CAL:RELOAD' in brick.asked


# ------------------------------------------------------------ EEPROM records

def test_crc32_is_the_standard_one():
    # The firmware uses binascii.crc32, so both ends must agree on this.
    assert eeprom.crc32(b'') == 0
    assert eeprom.crc32(b'123456789') == 0xCBF43926


def test_record_capacities():
    assert eeprom.capacity('identity') == 1008
    assert eeprom.capacity('data') == 7152


def test_unknown_record_is_refused():
    with pytest.raises(EepromError):
        eeprom.write_json(FakeBrick(), 1, {'a': 1}, record='nonsense')


def test_oversize_payload_is_refused_before_any_write():
    brick = FakeBrick()
    with pytest.raises(EepromError) as caught:
        eeprom.write_json(brick, 1, {'x': 'y' * 2000}, record='identity')
    assert 'does not fit' in str(caught.value)
    assert brick.asked == []        # nothing was sent to the board


def test_a_crc_disagreement_is_caught():
    """The board's CRC over what landed must match the host's."""
    brick = FakeBrick({
        'EEPROM:WRITEFRAME': "{'valid': True, 'payload_crc': 123}",
    })
    with pytest.raises(EepromError) as caught:
        eeprom.write_json(brick, 1, {'a': 1}, record='data')
    message = str(caught.value)
    assert 'no longer' in message and 'firmware' in message


def test_write_splits_on_page_boundaries():
    brick = FakeBrick()
    eeprom.write_bytes(brick, 1, 0x0410, bytes(100))
    writes = [c for c in brick.asked if c.startswith('EEPROM:WRITE ')]
    assert len(writes) == 4                      # 32 + 32 + 32 + 4
    offsets = [int(c.split()[2]) for c in writes]
    assert offsets == [0x0410, 0x0430, 0x0450, 0x0470]


# ------------------------------------------- the copy of the firmware layout

@pytest.mark.skipif(not FIRMWARE_EEPROM.exists(),
                    reason='firmware not alongside (installed wheel)')
def test_record_layout_matches_firmware():
    """This package's record offsets must equal the firmware's.

    A divergence here is the failure the CRC cross-check exists to catch at
    runtime; catching it in a test is cheaper.
    """
    text = FIRMWARE_EEPROM.read_text()
    for record, entry in eeprom.EEPROM_RECORDS.items():
        pattern = (rf"RECORD_{record.upper()}:\s*\{{'index':\s*(\d+),\s*"
                   rf"'frame':\s*(0x[0-9A-Fa-f]+),\s*\n?\s*"
                   rf"'payload':\s*(0x[0-9A-Fa-f]+),\s*"
                   rf"'limit':\s*(0x[0-9A-Fa-f]+)\}}")
        match = re.search(pattern, text)
        assert match, f'could not find the {record} record in {FIRMWARE_EEPROM}'
        index, frame, payload, limit = match.groups()
        assert int(index) == entry['index'], record
        assert int(frame, 16) == entry['frame'], record
        assert int(payload, 16) == entry['payload'], record
        assert int(limit, 16) == entry['limit'], record


@pytest.mark.skipif(not FIRMWARE_EEPROM.exists(),
                    reason='firmware not alongside (installed wheel)')
def test_firmware_frame_size_matches():
    text = FIRMWARE_EEPROM.read_text()
    match = re.search(r'^FRAME_SIZE = (\d+)', text, re.M)
    assert match and int(match.group(1)) == eeprom.FRAME_SIZE


# ------------------------------------------- return values the docs promise

class FakeConnection:
    """Stands in for the serial port under a Brick.

    ``replies`` maps a command to its answer; a command mapped to None gets
    no answer at all, the way the firmware treats *RST.
    """

    def __init__(self, replies):
        self.replies = replies
        self.sent = []

    def port(self):
        return '/dev/fake'

    def write(self, position, slot, command):
        self.sent.append(command)

    def query(self, position, slot, command, timeout=None):
        self.write(position, slot, command)
        reply = self.replies.get(command)
        if reply is None:
            raise BrickError(f'no reply to {command!r}')
        return reply

    def close(self):
        pass


def test_set_voltage_returns_a_number():
    source = VoltageSource(FakeBrick({'VOLT': '0.47'}), 3)
    assert source.set_voltage(0.47) == 0.47


def test_list_children_is_a_dict():
    from brick import Brick
    brick = Brick(connection=FakeConnection(
        {'LIST': "{0: 'E46550789F0E4A26'}"}))
    assert brick.list_children() == {0: 'E46550789F0E4A26'}


def test_reset_does_not_wait_for_an_answer_to_rst(monkeypatch):
    """*RST reloads the board and never replies.

    Waiting for that reply made reset() raise after 20 s every time, even
    though the reset had worked; the board answering UID? again is the
    signal instead.
    """
    import brick.mainframe as mainframe
    from brick import Brick
    monkeypatch.setattr(mainframe.time, 'sleep', lambda seconds: None)
    connection = FakeConnection({'*RST': None, 'UID?': 'E46550789F0E4A26'})
    brick = Brick(connection=connection)
    assert 'E46550789F0E4A26' in brick.reset()
    assert connection.sent == ['*RST', 'UID?']


def test_slots_is_an_indexable_read_only_attribute():
    """brick.slots[2] reads naturally; brick.slots = ... must not."""
    from brick import Brick
    brick = Brick(connection=FakeConnection({
        'SLOTS:INFO?': "{1: {'state': 'ready', 'type': 'DiodeReadout'}, "
                       "2: {'state': 'empty'}}"}))
    assert isinstance(brick.slots[1], DiodeReadout)
    assert brick.slots[2] is None
    assert brick.slots is brick.slots              # cached, not rebuilt
    with pytest.raises(AttributeError):
        brick.slots = {}


# ------------------------------------------------ one name for each board

def test_class_name_is_the_stored_type_name():
    """A Brick01-VoltageSource stores 'VoltageSource' and is a VoltageSource.

    The three used to differ (IsolatedVoltageSource / 'VoltageSource04'),
    which took a mapping to keep straight.
    """
    for type_name, cls in MODULE_CLASSES.items():
        assert cls.__name__ == type_name == cls.FIRMWARE_TYPE


@pytest.mark.skipif(not FIRMWARE_EEPROM.exists(),
                    reason='firmware not alongside (installed wheel)')
def test_firmware_knows_the_same_types():
    text = FIRMWARE_EEPROM.read_text()
    table = re.search(r'BRICK_TYPE_IDS = \{(.*?)\}', text, re.S).group(1)
    firmware = dict((name, int(number)) for number, name
                    in re.findall(r"(\d+): '(\w+)'", table))
    assert set(firmware) == set(MODULE_CLASSES)
    # The number is the one in the board's name: Brick01-VoltageSource.
    assert firmware == {'VoltageSource': 1, 'DiodeReadout': 2,
                        'ACResistanceBridge': 3}
