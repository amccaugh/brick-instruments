"""The Brick00 mainframe: the serial connection, and what is in each slot.

One ``Brick`` owns one serial port and hands out one object per occupied
slot. The division of responsibility is deliberate and worth stating,
because it decides where every method goes:

    Brick owns the slot. The module owns its own behaviour.

So initialising a blank brick, erasing a record and dumping raw bytes live
here -- they are type-independent, and they have to work on a slot that
holds nothing usable yet, where no module object exists. Measurement and
calibration live on the module, which is the only thing that knows which
calibration keys it has.

The raw EEPROM methods are underscored. Reading and writing those records
by hand is for repairing one or proving a layout, not for using an
instrument: set_calibration() and erase_calibration() on the module are
the supported way in, and they also make the brick re-read what they
wrote, which the raw writes do not.

Nothing here is a public attribute except ``slots``, and that is on
purpose: a method cannot be assigned to by mistake, and it keeps one way of
asking a brick anything. ``slots`` is the exception because it is indexed
-- ``brick.slots[2]`` -- and it is a read-only property, so assigning to it
raises. Sending a raw command is private for the same reason --
_query(), _query_literal() and _query_slot() reach anything the firmware
accepts, including what the package deliberately does not wrap, so they
are there for diagnosis rather than as a second way to drive an
instrument.
"""

import ast
import sys
import time

import serial
import serial.tools.list_ports

from . import eeprom
from .errors import BrickError, EepromError
from .modules import build_module

# _find_port is deliberately absent: it is importable by name but not
# advertised, because Brick() already does what it is for.
__all__ = ['Brick', 'Connection', 'find_bricks']

# boot.py puts one fact in each USB string descriptor: the manufacturer
# field says what kind of device this is, the product field says which
# individual board. So a name is a field access here, not a prefix strip.
UNNAMED_PRODUCT = 'unnamed'

# USB CDC ignores the baud rate, but pyserial wants a number.
BAUDRATE = 230400

# The mainframe answers on slot 255; bricks are slots 1-4.
MAINFRAME_SLOT = 255

# Generous by default, because several commands legitimately take seconds:
# EEPROM:ERASE:ALL about 2 s, a brick's RESTART about 1 s because it
# recalibrates, and NAVG 40 on an AC resistance bridge about 13 s.
DEFAULT_TIMEOUT = 5.0

# *RST pulses the stack's reset line for 0.5 s, then waits 0.5 s more before
# reloading. Nothing sent in that window is worth an answer.
RESET_QUIET_S = 1.5
SLOT_NUMBERS = (1, 2, 3, 4)


# The USB identity the mainframe's boot.py sets. Matching on this rather
# than on a device-name glob is what tells a mainframe apart from every
# other USB serial device on the machine -- an Arduino, a 3D printer, a
# Bluetooth modem -- all of which a glob for /dev/cu.usbmodem* would hand
# back as a candidate.
USB_VID = 0xD1C9
USB_PID = 0x5000


def find_bricks():
    """Every Brick mainframe on this machine, sorted by port.

    Each entry is
    ``{'port', 'serial_number', 'name', 'manufacturer'}``.

    ``name`` is whatever the board was assigned with ``_set_name()``, taken
    from the USB product string -- so it is here without opening the port,
    which is the whole reason boot.py puts it there. It is None on an
    unnamed board, and stale until a reset if the name was just changed.

    The raw product string is deliberately not also reported. The name
    *is* that string, so the two read identically on every named board,
    and a reader who sees both has to work out which one to trust.

    The serial number is the one thing here that belongs to the board
    rather than to this particular plugging-in. It is the QSPI flash
    chip's 64-bit ID, which is what CircuitPython puts in the USB serial
    descriptor and exactly what ``Brick.uid()`` returns -- so a serial
    number read once from a mainframe identifies it for as long as that
    board exists, while its port name changes every time it
    re-enumerates.

    One entry per *board*, not per port. With DEBUG = 1 the firmware
    enables a console CDC beside the data one, and both interfaces carry
    the same vid, pid, name and serial number -- so a board in debug mode
    presents as two indistinguishable ports. Reporting both made Brick()
    refuse to connect as though two mainframes were attached, and the
    error it raised suggested passing name= or serial_number=, neither of
    which can disambiguate interfaces of one board. The serial number is
    the board, so ports sharing one are grouped and the data CDC is what
    gets reported; see _data_port for how it is chosen.

    Anyone who wants the console port -- to watch a boot, say -- should
    enumerate with serial.tools.list_ports directly rather than expect it
    here, because it exists only in debug mode.
    """
    boards = {}
    for port in serial.tools.list_ports.comports():
        if (port.vid, port.pid) != (USB_VID, USB_PID):
            continue
        # Key on the serial number, falling back to the device for a board
        # too old to report one -- which keeps those listed separately
        # rather than silently collapsing them into one entry.
        key = port.serial_number or port.device
        boards.setdefault(key, []).append(port)

    found = []
    for ports in boards.values():
        port = _data_port(ports)
        product = port.product or _windows_product(port)
        found.append({'port': port.device,
                      'serial_number': port.serial_number,
                      'name': _name_from_product(product),
                      'manufacturer': port.manufacturer})
    return sorted(found, key=lambda entry: entry['port'])


def _windows_product(port):
    """The USB product string of a port's board, read from Windows, or None.

    pyserial fills ``product`` on macOS and Linux but never on Windows,
    where the COM port is a child interface (MI_00) of a USB composite
    device and the product string lives on that parent, as its
    DEVPKEY_Device_BusReportedDeviceDesc. The port's own copy of that
    property is the *interface* string ('CircuitPython CDC2 control'), not
    the name.

    The parent's instance ID is USB\\VID_xxxx&PID_xxxx\\<serial>, because
    Windows uses a device's USB serial number as its instance ID, so it
    can be located directly without walking the device tree. A board with
    no serial number gets a generated ID instead, and simply has no name
    here -- which is what it had before this existed.
    """
    if sys.platform != 'win32' or not port.serial_number:
        return None
    try:
        return _bus_reported_description(
            f'USB\\VID_{port.vid:04X}&PID_{port.pid:04X}\\'
            f'{port.serial_number}')
    except OSError:
        return None


def _bus_reported_description(instance_id):
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD),
                    ('Data3', wintypes.WORD), ('Data4', ctypes.c_ubyte * 8)]

    class DEVPROPKEY(ctypes.Structure):
        _fields_ = [('fmtid', GUID), ('pid', wintypes.ULONG)]

    # DEVPKEY_Device_BusReportedDeviceDesc:
    # {540b947e-8b40-45bc-a8a2-6a0b894cbda2}, 4
    key = DEVPROPKEY(GUID(0x540B947E, 0x8B40, 0x45BC,
                          (ctypes.c_ubyte * 8)(0xA8, 0xA2, 0x6A, 0x0B,
                                               0x89, 0x4C, 0xBD, 0xA2)), 4)
    CR_SUCCESS = 0
    DEVPROP_TYPE_STRING = 0x12

    cfgmgr32 = ctypes.WinDLL('cfgmgr32')
    devinst = wintypes.DWORD()
    if cfgmgr32.CM_Locate_DevNodeW(ctypes.byref(devinst),
                                   ctypes.c_wchar_p(instance_id),
                                   0) != CR_SUCCESS:
        return None
    prop_type = wintypes.ULONG()
    buffer = ctypes.create_unicode_buffer(256)
    size = wintypes.ULONG(ctypes.sizeof(buffer))
    if cfgmgr32.CM_Get_DevNode_PropertyW(
            devinst, ctypes.byref(key), ctypes.byref(prop_type),
            buffer, ctypes.byref(size), 0) != CR_SUCCESS:
        return None
    if prop_type.value != DEVPROP_TYPE_STRING:
        return None
    return buffer.value or None


def _data_port(ports):
    """Which of one board's ports is the data CDC.

    usb_cdc.enable(console=True, data=True) creates the console interface
    first and the data interface second, and a host enumerates them in
    that order, so the data CDC is the later device: usbmodem2103 beside
    usbmodem2101, ttyACM1 beside ttyACM0, COM4 beside COM3.

    Sorted on the trailing number rather than the whole string, because
    COM10 sorts before COM9 as text. Nothing here opens a port -- the
    alternative way to tell the two apart is to ask each one and see which
    answers, and keeping this side of the package free of that is worth a
    documented ordering assumption.
    """
    def ordering(port):
        digits = ''
        for character in reversed(port.device):
            if not character.isdigit():
                break
            digits = character + digits
        return (port.device[:len(port.device) - len(digits)],
                int(digits) if digits else -1)

    return sorted(ports, key=ordering)[-1]


def _name_from_product(product):
    """The assigned name in a USB product string, or None.

    The product field *is* the name. 'unnamed' is reserved for a board
    that has none, and firmware from before names existed reports
    something else entirely ('BrickVS'), which is also not a name -- but
    telling those two apart is not worth a special case, because both mean
    "look it up by serial number instead".
    """
    product = (product or '').strip()
    if not product or product == UNNAMED_PRODUCT:
        return None
    return product


def _describe(bricks):
    return ', '.join(f'{b["name"] or "unnamed"} / {b["serial_number"]} on '
                     f'{b["port"]}' for b in bricks) or 'none at all'


def _single_match(bricks, field, wanted):
    """The port of the one brick whose ``field`` matches, else raise.

    Matching ignores case; the error quotes what was asked for rather than
    the folded version of it, so it reads back as what was typed.
    """
    asked = str(wanted).strip()
    folded = asked.lower()
    matches = [b for b in bricks
               if (b[field] or '').strip().lower() == folded]
    if len(matches) == 1:
        return matches[0]['port']
    if not matches:
        raise BrickError(f'no Brick mainframe with {field} {asked!r}. '
                         f'Connected: {_describe(bricks)}')
    raise BrickError(
        f'{len(matches)} mainframes share the {field} {asked!r}, so it '
        f'cannot pick one; use serial_number=. '
        f'Connected: {_describe(bricks)}')


def _find_port(serial_number=None, name=None):
    """The port of one mainframe: by serial number, by name, or the only one.

    Raises rather than guessing when the answer is not unique, and says
    what it saw, because connecting to the wrong mainframe is the kind of
    mistake that produces plausible readings from the wrong instrument.

    A name is the friendlier handle and a serial number the reliable one:
    names are assigned by hand, so two boards can end up sharing one, which
    this reports rather than resolving.

    Underscored because it is almost never what you want. Brick() takes the
    same serial_number and name arguments and calls this itself, so it
    already resolves the board and already raises these errors;
    find_bricks() reports the port along with everything else. What is left
    for this is the narrow case of resolving which board you mean *without*
    opening the port -- a pre-flight check, or a port to hand to something
    outside this package -- which matters only because opening is not free:
    Connection takes the port exclusively and waits out a settle.

    Reach for it over find_bricks()[0]['port'], though, which is the same
    thing minus the part that matters: with two mainframes attached that
    silently picks one.
    """
    if serial_number is not None and name is not None:
        raise BrickError('pass a serial_number or a name, not both')
    bricks = find_bricks()
    if serial_number is not None:
        return _single_match(bricks, 'serial_number', serial_number)
    if name is not None:
        return _single_match(bricks, 'name', name)
    if not bricks:
        others = [p.device for p in serial.tools.list_ports.comports()]
        raise BrickError(
            f'no Brick mainframe found (looked for USB '
            f'{USB_VID:04X}:{USB_PID:04X}). '
            + (f'Serial ports present: {", ".join(others)}. '
               if others else 'No serial ports at all. ')
            + 'If this board\'s boot.py predates set_usb_identification, '
              'pass its port explicitly.')
    if len(bricks) > 1:
        raise BrickError(
            f'{len(bricks)} mainframes connected, so pass name= or '
            f'serial_number= to say which: {_describe(bricks)}')
    return bricks[0]['port']


def parse_literal(reply):
    """Parse a dict- or list-shaped reply, else return it unchanged.

    The firmware formats these as Python literals rather than JSON, with
    floats at %.9g so a float32 round-trips exactly.
    """
    try:
        return ast.literal_eval(reply)
    except (ValueError, SyntaxError):
        return reply


class Connection:
    """One serial port, shared by the mainframe and all of its modules.

    Held open rather than opened per command. That is the right choice
    *because* it is shared: the four slots and the mainframe are one port,
    and an object that opens its own cannot coexist with another.
    """

    def __init__(self, port=None, serial_number=None, name=None,
                 timeout=DEFAULT_TIMEOUT, settle=0.3):
        if port is None:
            port = _find_port(serial_number, name)
        elif serial_number is not None or name is not None:
            raise BrickError('pass a port, a serial_number or a name, '
                             'not more than one')
        self._port = port
        self._serial = serial.Serial(port, BAUDRATE, timeout=timeout)
        # The firmware's event loop needs a moment after the port opens.
        time.sleep(settle)
        self._serial.reset_input_buffer()

    def port(self):
        """The serial port this connection was opened on."""
        return self._port

    def close(self):
        self._serial.close()

    def write(self, position, slot, command):
        # Flushing first is not optional on a held-open port: one abandoned
        # reply otherwise becomes the answer to the next command, and
        # everything after it is off by one.
        self._serial.reset_input_buffer()
        self._serial.write(f'{position} {slot} {command}\n'.encode())
        self._serial.flush()

    def query(self, position, slot, command, timeout=None):
        """Send one command and return its single-line reply."""
        self.write(position, slot, command)
        previous = self._serial.timeout
        if timeout is not None:
            self._serial.timeout = timeout
        try:
            reply = self._serial.readline().decode(errors='replace').strip()
        finally:
            self._serial.timeout = previous
        if not reply:
            raise BrickError(f'no reply to {command!r} '
                             f'(slot {slot}, {self._port})')
        if reply.startswith('Error'):
            raise BrickError(reply)
        return reply


class Brick:
    """A Brick00 mainframe and the modules plugged into it.

    >>> brick = Brick()                    # the only one connected
    >>> brick = Brick(name='flaming-spoon')               # by its name
    >>> brick = Brick(serial_number='E46550789F0E4A26')   # by its serial
    >>> brick = Brick('/dev/cu.usbmodem2101')             # by its port
    >>> brick.slots
    {1: DiodeReadout(slot=1), 2: ACResistanceBridge(slot=2),
     3: VoltageSource(slot=3), 4: None}

    Prefer the serial number over the port when a script has to find the
    same board twice: the port name changes whenever the board
    re-enumerates, and find_bricks() lists what is connected.
    """

    def __init__(self, port=None, serial_number=None, name=None, position=0,
                 timeout=DEFAULT_TIMEOUT, connection=None):
        self._connection = connection or Connection(
            port, serial_number=serial_number, name=name, timeout=timeout)
        self._position = position
        self._slots = None

    def port(self):
        """The serial port this mainframe was found on.

        Worth reporting in a log: it is the part that changes between
        plugging the board in, where uid() is the part that does not.
        """
        return self._connection.port()

    # ------------------------------------------------------------ plumbing

    def close(self):
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False

    def __repr__(self):
        return f'Brick({self._connection.port()!r})'

    def _query(self, command, timeout=None):
        """Send a command to the mainframe itself (slot 255)."""
        return self._connection.query(self._position, MAINFRAME_SLOT, command,
                                     timeout=timeout)

    def _query_literal(self, command, timeout=None):
        return parse_literal(self._query(command, timeout=timeout))

    def _query_slot(self, slot, command, timeout=None):
        """Send a command to one slot. Used by the module objects."""
        return self._connection.query(self._position, slot, command,
                                     timeout=timeout)

    # ---------------------------------------------------------------- slots

    @property
    def slots(self):
        """``{slot number: module, None or placeholder}``, cached.

        The one attribute on Brick, because it is the thing you index:
        ``brick.slots[2]``. It is read-only, so ``brick.slots = ...`` raises
        rather than silently replacing the mainframe's view of its slots;
        rescan_slots() is how that view changes.

        Built from SLOTS:INFO?, which reports each slot's state as a dict.
        SLOTS? is the human-readable version and its wording has changed
        more than once, so it is deliberately not parsed here.
        """
        if self._slots is None:
            self._slots = self._build_slots()
        return self._slots

    def rescan_slots(self):
        """Re-enumerate on the board, then rebuild the slot objects.

        Needed after physically swapping a brick. Initialising a slot does
        this for you.
        """
        self._query('RESCAN', timeout=20.0)
        self._slots = self._build_slots()
        return self._slots

    def _build_slots(self):
        listing = self._query_literal('SLOTS:INFO?')
        if not isinstance(listing, dict):
            raise BrickError(f'could not parse SLOTS:INFO?: {listing!r}')
        return {slot: build_module(self, slot, listing.get(slot, {}))
                for slot in SLOT_NUMBERS}

    def types(self):
        """The brick types this firmware has drivers for."""
        return self._query_literal('TYPES?')

    # ------------------------------------------------------------ the board

    def identify(self):
        return self._query('*IDN?')

    def uid(self):
        return self._query('UID?')

    def name(self):
        """This board's assigned name, or None.

        Read from the board's NVM, so it is the live value. What the host
        sees when it enumerates USB -- find_bricks()['name'] -- is the name
        as of the last reset, so the two differ between assigning a name
        and resetting.

        Bare rather than get_name() to sit with uid(), identify(), status()
        and types(): the get_/set_ pair is for the bricks, where a getter
        has a setter beside it. Naming a board is a one-off bring-up step
        rather than something a script does, so there is no public setter
        here to pair with.
        """
        name = self._query('NAME?')
        return None if name == 'none' else name

    def _set_name(self, name):
        """Assign this board a name, e.g. 'flaming-spoon'.

        Underscored because this is a bring-up step, not an operation: a
        board is named once, by whoever puts it on the bench, and every
        script and saved dataset that refers to it afterwards means the
        name it had. Renaming a board in use quietly breaks all of them,
        and nothing warns you, because the name is only a label. Reach for
        it deliberately.

        Letters, digits, hyphen and underscore, up to 32 characters. It is
        stored in NVM immediately and travels with the board, since nothing
        about it lives on this computer.

        It does not reach the USB product string until the board resets,
        because that descriptor is built in boot.py before USB comes up.
        Until then find_bricks() still reports the old name, so
        hard_reset() afterwards if a script is about to look the board up
        by name.
        """
        return self._query(f'NAME {name}')

    def _clear_name(self):
        """Remove this board's assigned name. Also takes a reset to show.

        Underscored for the same reason as _set_name: it is a rename, to
        nothing.
        """
        return self._query('NAME:CLEAR')

    def status(self):
        """``{'+5V', 'VDC', 'source', '5V_ok'}`` -- the supply rails."""
        return self._query_literal('STATUS')

    def free_memory(self):
        """Free heap on the board, in bytes."""
        return int(self._query('MEM?'))

    def debug(self, enabled=None):
        """Console output. Changing it needs a hard reset to take effect."""
        if enabled is None:
            return int(self._query('DEBUG?')) == 1
        return self._query(f'DEBUG {int(bool(enabled))}')

    def reset(self, timeout=20.0):
        """Reset every brick and re-enumerate, by reloading the mainframe.

        The firmware answers *RST by resetting any stacked boards and then
        reloading itself, so it never replies. This used to wait for that
        reply and raise after 20 s every time, even though the reset had
        worked. Now it sends the command, waits for the board to answer
        again -- a reload keeps USB up, so the same connection carries on,
        unlike hard_reset() -- and returns once it does: about 5 s.

        Only the parent can do this, since it owns the shared reset line.
        """
        if self._position != 0:
            raise BrickError('reset() resets the whole stack, so it has to '
                             'be sent to the parent, position 0')
        self._connection.write(self._position, MAINFRAME_SLOT, '*RST')
        self._slots = None
        # The reset pulse and the reload delay are a second between them,
        # and asking during that second would get an answer from the board
        # that is about to go away.
        time.sleep(RESET_QUIET_S)
        deadline = time.monotonic() + timeout
        while True:
            try:
                uid = self._query('UID?', timeout=1.0)
                break
            except BrickError:
                if time.monotonic() > deadline:
                    raise BrickError(f'the mainframe did not answer within '
                                     f'{timeout:.0f} s of *RST')
        # Each attempt made while the board was still starting is answered
        # once its event loop runs. Let those land, so the next command's
        # flush throws them away instead of reading one as its answer.
        time.sleep(0.3)
        return f'Reset complete -- {uid} answering again'

    def hard_reset(self):
        """Full RP2040 reset, so boot.py runs again.

        There is no reply: the USB interface disappears with the reset, so
        the connection has to be reopened afterwards.
        """
        self._connection.write(self._position, MAINFRAME_SLOT, '*HARDRESET')
        self._slots = None

    def list_children(self):
        """Every board in the stack, ``{position: uid}``."""
        return self._query_literal('LIST')

    def _scan_i2c(self, slot):
        """Every I2C address answering on one slot.

        A bus diagnostic: on a healthy brick the answer is always ['0x50'],
        its ID EEPROM. Useful when a slot reports empty and you want to
        know whether anything is there at all.
        """
        return self._query_literal(f'I2C:SCAN {slot}')

    # --------------------------------------------------------------- EEPROM
    #
    # Slot-level, so they live here rather than on a module: they are
    # type-independent, and initialising has to work on a slot where no
    # module object exists yet.

    def provision_slot(self, slot, brick_type):
        """Write a brick's type into its ID EEPROM, then re-enumerate.

        The whole out-of-box procedure for a new daughter board, done once
        per board: an Unprovisioned slot becomes a working brick. It is the
        one public call that writes a brick's identity, and it overwrites
        whatever type is already stored, so it is also how a board stored
        as the wrong type is corrected. Calibration is untouched.

        Only the type is stored; a revision belongs on the silkscreen where
        it cannot disagree with the board it is printed on.
        ``brick.types()`` lists what this firmware accepts.
        """
        self._query(f'EEPROM:PROVISION {slot} {brick_type}', timeout=20.0)
        self.rescan_slots()
        return self.slots[slot]

    def _read_eeprom(self, slot):
        """The slot's identity record."""
        return self._query_literal(f'EEPROM? {slot}')

    def _eeprom_json(self, slot, record='identity'):
        """A record's stored JSON text, exactly as it sits on the chip."""
        return self._query(f'EEPROM:JSON? {slot} {record}')

    def _eeprom_frame(self, slot, record='identity'):
        return eeprom.frame(self, slot, record)

    def _eeprom_records(self):
        """``{record: capacity in bytes}``."""
        return self._query_literal('EEPROM:RECORDS?')

    def _dump_eeprom(self, slot, offset=0, length=32):
        return eeprom.dump(self, slot, offset, length)

    def _write_eeprom(self, slot, offset, data):
        return eeprom.write_bytes(self, slot, offset, data)

    def _read_json(self, slot, record='data'):
        return eeprom.read_json(self, slot, record)

    def _eeprom_text(self, slot, record='data', indent=2):
        """A record's JSON, pretty-printed for reading.

        The board stores it compact to save space, and eeprom_json() gives
        you those bytes exactly; this is the same document laid out for a
        human, reassembled from as many reads as it takes.
        """
        import json
        document, header = self._read_json(slot, record)
        if document is None:
            raise EepromError(f'the {record} record in slot {slot} is '
                              f'unusable: {header.get("error")}')
        return json.dumps(document, indent=indent, sort_keys=True)

    def _write_json(self, slot, document, record='data'):
        return eeprom.write_json(self, slot, document, record)

    def _erase_record(self, slot, record):
        """Invalidate one record. Erasing 'data' drops the calibration and
        keeps the identity, so the brick stays identified."""
        result = self._query(f'EEPROM:ERASE {slot} {record}')
        self._slots = None
        return result

    def _erase_all(self, slot):
        """Blank a brick's whole EEPROM, back to how the chip ships.

        About 2 s, during which the board answers nothing else. This throws
        away the brick's identity too, so the slot reports unprovisioned
        afterwards until provision_slot() runs.
        """
        result = self._query(f'EEPROM:ERASE:ALL {slot}',
                             timeout=eeprom.ERASE_ALL_TIMEOUT)
        self._slots = None
        return result
