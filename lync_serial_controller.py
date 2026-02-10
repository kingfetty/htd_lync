import socket
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional


HEADER_1 = 0x02
HEADER_2 = 0x00


@dataclass
class Zone:
    zone_number: int
    power: bool = False
    mute: bool = False
    dnd: bool = False
    source: int = 0
    volume: int = 0
    zone_name: str = ""


@dataclass
class ZoneStatus:
    zone: int
    power: bool
    mute: bool
    dnd: bool
    volume: int
    source: int

    @staticmethod
    def from_bytes(data: bytes, start: int) -> "ZoneStatus":
        status_byte = data[start + 4]
        power = bool(status_byte & 0x01)
        mute = bool(status_byte & 0x02)
        dnd = bool(status_byte & 0x04)
        source = data[start + 8] + 1
        volume_byte = data[start + 9]
        if volume_byte == 0:
            volume = 60
        elif volume_byte <= 196:
            volume = 0
        else:
            volume = volume_byte - 196
        return ZoneStatus(
            zone=data[start + 2],
            power=power,
            mute=mute,
            dnd=dnd,
            volume=volume,
            source=source,
        )


@dataclass
class ZoneExists:
    zones: List[bool]
    keypads: List[bool]

    @staticmethod
    def _int_to_bits_16(value: int) -> List[bool]:
        return [bool(value & (1 << bit)) for bit in range(16)]

    @staticmethod
    def from_bytes(data: bytes, start: int) -> "ZoneExists":
        zones_val = data[start + 5] + (data[start + 7] * 256)
        keypads_val = data[start + 6] + (data[start + 8] * 256)
        return ZoneExists(
            zones=ZoneExists._int_to_bits_16(zones_val),
            keypads=ZoneExists._int_to_bits_16(keypads_val),
        )


@dataclass
class ZoneName:
    zone_address: int
    name: str

    @staticmethod
    def from_bytes(data: bytes, start: int) -> "ZoneName":
        zone_address = data[start + 15]
        name = _ascii_until_null(data[start + 4 :])
        return ZoneName(zone_address=zone_address, name=name)


@dataclass
class ZoneSourceName:
    channel: int
    name: str

    @staticmethod
    def from_bytes(data: bytes, start: int) -> "ZoneSourceName":
        channel = data[start + 15] + 1
        name = _ascii_until_null(data[start + 4 :])
        return ZoneSourceName(channel=channel, name=name)


class CommonCommand:
    class Cmds:
        MP3_REPEAT = 0x01
        COMMON = 0x04
        QUERY_ALL = 0x05
        SET_ZONE_NAME = 0x06
        SET_SOURCE_NAME = 0x07
        QUERY_ID_CODE = 0x08
        RECALL_FILE = 0x0A
        SAVE_FILE = 0x0B
        QUERY_ALL_ZONE_STATUS = 0x0C
        QUERY_ZONE_NAME = 0x0D
        QUERY_SOURCE_NAME = 0x0E
        VOLUME_SET = 0x15
        BALANCE_SET = 0x16
        TREBLE_SET = 0x17
        BASS_SET = 0x18
        SET_ECHO = 0x19
        SET_AUDIO_DEFAULT = 0x1C
        SET_NAME_DEFAULT = 0x1E

    def __init__(self) -> None:
        self._bytes: List[int] = []

    @property
    def bytes(self) -> bytes:
        return bytes(self._bytes)

    def _start(self, zone: int, command: int) -> None:
        self._bytes = [HEADER_1, HEADER_2, zone, command]

    def _checksum(self) -> None:
        checksum = sum(self._bytes) & 0xFF
        self._bytes.append(checksum)


class PowerCommand(CommonCommand):
    def __init__(self, zone: int, on: bool) -> None:
        super().__init__()
        self._start(zone, self.Cmds.COMMON)
        self._bytes.append(87 if on else 88)
        self._checksum()


class MuteCommand(CommonCommand):
    def __init__(self, zone: int, on: bool) -> None:
        super().__init__()
        self._start(zone, self.Cmds.COMMON)
        self._bytes.append(30 if on else 31)
        self._checksum()


class DNDCommand(CommonCommand):
    def __init__(self, zone: int, on: bool) -> None:
        super().__init__()
        self._start(zone, self.Cmds.COMMON)
        self._bytes.append(89 if on else 90)
        self._checksum()


class SourceSelectCommand(CommonCommand):
    def __init__(self, zone: int, source: int) -> None:
        super().__init__()
        self._start(zone, self.Cmds.COMMON)
        if source <= 12:
            self._bytes.append(source + 15)
        else:
            self._bytes.append(source + 86)
        self._checksum()


class QueryAllZoneStatusCommand(CommonCommand):
    def __init__(self) -> None:
        super().__init__()
        self._start(0, self.Cmds.QUERY_ALL)
        self._bytes.append(0)
        self._checksum()


class QueryAllZoneCompleteStatusCommand(CommonCommand):
    def __init__(self) -> None:
        super().__init__()
        self._start(0, self.Cmds.QUERY_ALL_ZONE_STATUS)
        self._bytes.append(0)
        self._checksum()


class VolumeSetCommand(CommonCommand):
    def __init__(self, zone: int, volume: int) -> None:
        super().__init__()
        self._start(zone, self.Cmds.VOLUME_SET)
        self._bytes.append(196 + volume)
        self._checksum()


class QueryZoneNameCommand(CommonCommand):
    def __init__(self, zone: int) -> None:
        super().__init__()
        self._start(zone, self.Cmds.QUERY_ZONE_NAME)
        self._bytes.append(0)
        self._checksum()


class QuerySourceNameCommand(CommonCommand):
    def __init__(self, source: int) -> None:
        super().__init__()
        self._start(0x01, self.Cmds.QUERY_SOURCE_NAME)
        self._bytes.append(source)
        self._checksum()


class SetEchoStatusCommand(CommonCommand):
    def __init__(self, status: bool) -> None:
        super().__init__()
        self._start(0x00, self.Cmds.SET_ECHO)
        self._bytes.append(0xFF if status else 0x00)
        self._checksum()


class QueryIDCommand(CommonCommand):
    def __init__(self) -> None:
        super().__init__()
        self._start(0x00, self.Cmds.QUERY_ID_CODE)
        self._bytes.append(0x00)
        self._checksum()


class SetZoneNameCommand(CommonCommand):
    def __init__(self, zone: int, name: str) -> None:
        super().__init__()
        self._start(zone, self.Cmds.SET_ZONE_NAME)
        self._bytes.append(0)
        self._bytes.extend(_encode_name_payload(name))
        self._bytes.append(0)
        self._checksum()


class SetSourceNameCommand(CommonCommand):
    def __init__(self, source: int, name: str) -> None:
        super().__init__()
        self._start(0, self.Cmds.SET_SOURCE_NAME)
        self._bytes.append(source)
        self._bytes.extend(_encode_name_payload(name))
        self._bytes.append(0)
        self._checksum()


class LyncSerialController:
    def __init__(self, logger: Optional[Callable[[str], None]] = None) -> None:
        self._socket: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self.logger = logger
        self._rx_buffer = bytearray()

        self.zones: List[Zone] = []
        self.sources: Dict[int, str] = {}

        self.on_zone_updated: List[Callable[[ZoneStatus], None]] = []
        self.on_zone_exists: List[Callable[[ZoneExists], None]] = []
        self.on_zone_name: List[Callable[[ZoneName], None]] = []
        self.on_source_name: List[Callable[[ZoneSourceName], None]] = []
        self.on_echo_data: List[Callable[[str], None]] = []

    def start(self, host: str, port: int = 10006) -> None:
        try:
            self._socket = socket.create_connection((host, port), timeout=0.5)
            self._socket.settimeout(0.5)
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._reader_loop, daemon=True)
            self._thread.start()
        except Exception as exc:
            self._log(f"TCP start failed: {exc}")

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        if self._socket:
            try:
                self._socket.close()
            except Exception as exc:
                self._log(f"TCP close failed: {exc}")
        self._socket = None

    def set_echo(self, echo: bool) -> None:
        self.send_command(SetEchoStatusCommand(echo))

    def send_command(self, command: CommonCommand) -> None:
        if not self._socket:
            return
        self._log(f"Send: {list(command.bytes)}")
        self._socket.sendall(command.bytes)

    def get_all_zone_status(self) -> None:
        self.send_command(QueryAllZoneCompleteStatusCommand())

    def get_all_status(self) -> None:
        self.send_command(QueryAllZoneStatusCommand())

    def get_zone_name(self, zone: int) -> None:
        self.send_command(QueryZoneNameCommand(zone))

    def get_source_name(self, source: int) -> None:
        self.send_command(QuerySourceNameCommand(source))

    def set_source_name(self, source: int, name: str) -> None:
        self.send_command(SetSourceNameCommand(source, name))

    def set_zone_name(self, zone: int, name: str) -> None:
        self.send_command(SetZoneNameCommand(zone, name))

    def set_volume(self, zone: int, volume: int) -> None:
        self.send_command(VolumeSetCommand(zone, volume))

    def set_mute(self, zone: int, on: bool) -> None:
        self.send_command(MuteCommand(zone, on))

    def set_power(self, zone: int, on: bool) -> None:
        self.send_command(PowerCommand(zone, on))

    def set_source(self, zone: int, source: int) -> None:
        self.send_command(SourceSelectCommand(zone, source))

    def set_dnd(self, zone: int, on: bool) -> None:
        self.send_command(DNDCommand(zone, on))

    def query_id(self) -> None:
        self.send_command(QueryIDCommand())

    def _reader_loop(self) -> None:
        while not self._stop_event.is_set():
            if not self._socket:
                break
            try:
                self._read_once()
            except socket.timeout:
                time.sleep(0.05)
            except Exception as exc:
                self._log(f"Socket read failed: {exc}")

    def _read_once(self) -> None:
        if not self._socket:
            return
        data = self._socket.recv(4096)
        if not data:
            self._stop_event.set()
            return
        self._log(f"Recv: {list(data)}")
        self._rx_buffer.extend(data)
        self._parse_buffer()

    def _parse_buffer(self) -> None:
        pos = 0
        while True:
            if len(self._rx_buffer) - pos <= 3:
                break
            cmd = self._rx_buffer[pos + 3]
            if cmd == 0x05:
                if len(self._rx_buffer) - pos < 14:
                    break
                pos = self._handle_zone_status(self._rx_buffer, pos)
            elif cmd == 0x06:
                if len(self._rx_buffer) - pos < 14:
                    break
                pos = self._handle_zone_exists(self._rx_buffer, pos)
            elif cmd == 0x09:
                if len(self._rx_buffer) - pos < 6:
                    break
                pos += 6
            elif cmd == 0x0C:
                if len(self._rx_buffer) - pos < 18:
                    break
                pos = self._handle_zone_source_name(self._rx_buffer, pos)
            elif cmd == 0x0D:
                if len(self._rx_buffer) - pos < 18:
                    break
                pos = self._handle_zone_name(self._rx_buffer, pos)
            elif cmd == 0x0E:
                if len(self._rx_buffer) - pos < 18:
                    break
                pos = self._handle_zone_source_name(self._rx_buffer, pos)
            elif cmd == 0x11:
                if len(self._rx_buffer) - pos < 70:
                    break
                pos += 70
            elif cmd == 0x12:
                if len(self._rx_buffer) - pos < 70:
                    break
                pos += 70
            elif cmd == 0x13:
                if len(self._rx_buffer) - pos < 5:
                    break
                pos += 5
            elif cmd == 0x14:
                next_header = _find_next_header(self._rx_buffer, pos + 1)
                if next_header is None:
                    break
                pos = next_header
            else:
                next_header = _find_next_header(self._rx_buffer, pos + 1)
                if next_header is None:
                    break
                text = bytes(self._rx_buffer[pos:next_header])
                self._emit(self.on_echo_data, text.decode("ascii", errors="ignore"))
                pos = next_header

        if pos > 0:
            del self._rx_buffer[:pos]

    def _handle_zone_status(self, buffer: bytes, pos: int) -> int:
        if len(buffer) >= pos + 14 and _check_sum(buffer, pos, 14):
            status = ZoneStatus.from_bytes(buffer, pos)
            with self._lock:
                existing = next(
                    (z for z in self.zones if z.zone_number == status.zone), None
                )
                if existing is None:
                    zone = Zone(zone_number=status.zone)
                    self.zones.append(zone)
                else:
                    zone = existing
                zone.dnd = status.dnd
                zone.power = status.power
                zone.source = status.source
                zone.volume = status.volume
                zone.mute = status.mute
            self._emit(self.on_zone_updated, status)
        return pos + 14

    def _handle_zone_exists(self, buffer: bytes, pos: int) -> int:
        if len(buffer) >= pos + 14 and _check_sum(buffer, pos, 14):
            report = ZoneExists.from_bytes(buffer, pos)
            self._emit(self.on_zone_exists, report)
        return pos + 14

    def _handle_zone_source_name(self, buffer: bytes, pos: int) -> int:
        if len(buffer) >= pos + 18 and _check_sum(buffer, pos, 18):
            source = ZoneSourceName.from_bytes(buffer, pos)
            with self._lock:
                self.sources[source.channel] = source.name
            self._emit(self.on_source_name, source)
        return pos + 18

    def _handle_zone_name(self, buffer: bytes, pos: int) -> int:
        if len(buffer) >= pos + 18 and _check_sum(buffer, pos, 18):
            name = ZoneName.from_bytes(buffer, pos)
            with self._lock:
                zone = next(
                    (z for z in self.zones if z.zone_number == name.zone_address), None
                )
                if zone:
                    zone.zone_name = name.name
            self._emit(self.on_zone_name, name)
        return pos + 18

    def _skip_until_header(self, buffer: bytes, pos: int) -> int:
        try:
            while pos <= len(buffer):
                pos += 1
                if buffer[pos] == HEADER_1 and buffer[pos + 1] == HEADER_2:
                    break
        except Exception:
            pass
        return pos

    def _parse_echo(self, buffer: bytes, pos: int) -> int:
        start = pos
        try:
            while pos <= len(buffer):
                pos += 1
                if buffer[pos] == HEADER_1 and buffer[pos + 1] == HEADER_2:
                    text = buffer[start:pos]
                    self._emit(self.on_echo_data, text.decode("ascii", errors="ignore"))
                    break
        except Exception:
            self._emit(self.on_echo_data, buffer.decode("ascii", errors="ignore"))
        return pos

    def _emit(self, callbacks: List[Callable], payload) -> None:
        for callback in callbacks:
            try:
                callback(payload)
            except Exception as exc:
                self._log(f"Callback failed: {exc}")

    def _log(self, message: str) -> None:
        if self.logger:
            self.logger(message)


def _check_sum(data: bytes, start: int, length: int) -> bool:
    segment = data[start : start + length]
    total = sum(segment[:-1]) & 0xFF
    return total == segment[-1]


def _encode_name_payload(name: str) -> List[int]:
    trimmed = name[:10]
    encoded = list(trimmed.encode("ascii", errors="ignore"))
    encoded.extend([0] * (10 - len(encoded)))
    return encoded


def _ascii_until_null(data: bytes) -> str:
    collected = []
    for byte in data:
        if byte == 0x00:
            break
        collected.append(byte)
    return bytes(collected).decode("ascii", errors="ignore")


def _find_next_header(data: bytearray, start: int) -> Optional[int]:
    max_index = len(data) - 1
    for index in range(start, max_index):
        if data[index] == HEADER_1 and data[index + 1] == HEADER_2:
            return index
    return None
