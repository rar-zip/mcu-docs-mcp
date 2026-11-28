"""CMSIS-SVD XML parser, register/bitfield search, and 32-bit hex decoder."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def _parse_int(value: str | None, default: int = 0) -> int:
    if not value:
        return default
    text = value.strip().lower()
    if text.startswith("0x"):
        return int(text, 16)
    if text.startswith("0b"):
        return int(text, 2)
    if text.startswith("#"):
        return int(text[1:].replace("x", "0"), 2)
    return int(text, 0)


def _clean_text(elem: ET.Element | None, tag: str, default: str = "") -> str:
    if elem is None:
        return default
    child = elem.find(tag)
    if child is None or child.text is None:
        return default
    return re.sub(r"\s+", " ", child.text).strip()


def _parse_bit_range(field_elem: ET.Element) -> tuple[int, int]:
    """Return (lsb, width) from CMSIS-SVD bitOffset/bitWidth, bitRange, or lsb/msb."""
    bit_range = _clean_text(field_elem, "bitRange")
    if bit_range:
        m = re.match(r"\[(\d+):(\d+)\]", bit_range)
        if m:
            msb, lsb = int(m.group(1)), int(m.group(2))
            return lsb, max(1, msb - lsb + 1)
    lsb_txt = _clean_text(field_elem, "lsb")
    msb_txt = _clean_text(field_elem, "msb")
    if lsb_txt and msb_txt:
        lsb, msb = int(lsb_txt), int(msb_txt)
        return lsb, max(1, msb - lsb + 1)
    offset = _parse_int(_clean_text(field_elem, "bitOffset"), 0)
    width = _parse_int(_clean_text(field_elem, "bitWidth"), 1)
    return offset, max(1, width)


@dataclass
class SvdField:
    name: str
    lsb: int
    width: int
    access: str
    description: str
    enumerated_values: dict[int, str] = field(default_factory=dict)

    @property
    def msb(self) -> int:
        return self.lsb + self.width - 1

    @property
    def bit_range(self) -> str:
        return f"[{self.msb}:{self.lsb}]" if self.width > 1 else f"[{self.lsb}]"

    @property
    def mask(self) -> int:
        return ((1 << self.width) - 1) << self.lsb

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "bit_range": self.bit_range,
            "lsb": self.lsb,
            "msb": self.msb,
            "width": self.width,
            "mask": f"0x{self.mask:08X}",
            "access": self.access,
            "description": self.description,
            "enumerated_values": {str(k): v for k, v in self.enumerated_values.items()},
        }


@dataclass
class SvdRegister:
    peripheral: str
    base_address: int
    name: str
    address_offset: int
    size: int
    reset_value: int
    access: str
    description: str
    fields: list[SvdField] = field(default_factory=list)

    @property
    def absolute_address(self) -> int:
        return self.base_address + self.address_offset

    def to_dict(self) -> dict:
        return {
            "peripheral": self.peripheral,
            "base_address": f"0x{self.base_address:08X}",
            "register": self.name,
            "full_name": f"{self.peripheral}_{self.name}",
            "address_offset": f"0x{self.address_offset:04X}",
            "absolute_address": f"0x{self.absolute_address:08X}",
            "size_bits": self.size,
            "reset_value": f"0x{self.reset_value:08X}",
            "access": self.access,
            "description": self.description,
            "fields": [f.to_dict() for f in self.fields],
        }


@dataclass
class SvdPeripheral:
    name: str
    base_address: int
    group_name: str
    description: str
    registers: dict[str, SvdRegister] = field(default_factory=dict)


class SvdDatabase:
    """In-memory CMSIS-SVD register and bitfield database."""

    def __init__(self, device_name: str, peripherals: dict[str, SvdPeripheral]) -> None:
        self.device_name = device_name
        self.peripherals = peripherals

    @classmethod
    def from_file(cls, path: str | Path) -> "SvdDatabase":
        tree = ET.parse(str(path))
        root = tree.getroot()
        device_name = _clean_text(root, "name", Path(path).stem)
        default_size = _parse_int(_clean_text(root, "size"), 32)
        default_reset = _parse_int(_clean_text(root, "resetValue"), 0)
        default_access = _clean_text(root, "access", "read-write")

        peripherals: dict[str, SvdPeripheral] = {}
        periph_elems = root.findall("./peripherals/peripheral")
        pending_derived: list[tuple[ET.Element, str]] = []

        for p_elem in periph_elems:
            name = _clean_text(p_elem, "name")
            if not name:
                continue
            derived_from = p_elem.attrib.get("derivedFrom")
            if derived_from and derived_from not in peripherals:
                pending_derived.append((p_elem, derived_from))
                continue
            peripherals[name] = cls._parse_peripheral(
                p_elem, peripherals, default_size, default_reset, default_access
            )

        for p_elem, derived_from in pending_derived:
            name = _clean_text(p_elem, "name")
            peripherals[name] = cls._parse_peripheral(
                p_elem, peripherals, default_size, default_reset, default_access
            )

        return cls(device_name=device_name, peripherals=peripherals)

    @staticmethod
    def _parse_peripheral(
        p_elem: ET.Element,
        existing: dict[str, SvdPeripheral],
        default_size: int,
        default_reset: int,
        default_access: str,
    ) -> SvdPeripheral:
        name = _clean_text(p_elem, "name")
        base_address = _parse_int(_clean_text(p_elem, "baseAddress"), 0)
        derived_from = p_elem.attrib.get("derivedFrom")
        base_periph = existing.get(derived_from) if derived_from else None

        group_name = _clean_text(p_elem, "groupName") or (base_periph.group_name if base_periph else name)
        description = _clean_text(p_elem, "description") or (base_periph.description if base_periph else "")

        registers: dict[str, SvdRegister] = {}
        if base_periph is not None:
            for r_name, r_obj in base_periph.registers.items():
                registers[r_name] = SvdRegister(
                    peripheral=name,
                    base_address=base_address,
                    name=r_obj.name,
                    address_offset=r_obj.address_offset,
                    size=r_obj.size,
                    reset_value=r_obj.reset_value,
                    access=r_obj.access,
                    description=r_obj.description,
                    fields=list(r_obj.fields),
                )

        p_size = _parse_int(_clean_text(p_elem, "size"), default_size)
        p_reset = _parse_int(_clean_text(p_elem, "resetValue"), default_reset)
        p_access = _clean_text(p_elem, "access", default_access)

        for r_elem in p_elem.findall("./registers/register"):
            r_name = _clean_text(r_elem, "name")
            if not r_name:
                continue
            r_offset = _parse_int(_clean_text(r_elem, "addressOffset"), 0)
            r_size = _parse_int(_clean_text(r_elem, "size"), p_size)
            r_reset = _parse_int(_clean_text(r_elem, "resetValue"), p_reset)
            r_access = _clean_text(r_elem, "access", p_access)
            r_desc = _clean_text(r_elem, "description")

            fields: list[SvdField] = []
            for f_elem in r_elem.findall("./fields/field"):
                f_name = _clean_text(f_elem, "name")
                if not f_name:
                    continue
                lsb, width = _parse_bit_range(f_elem)
                f_access = _clean_text(f_elem, "access", r_access)
                f_desc = _clean_text(f_elem, "description")
                enums: dict[int, str] = {}
                for ev in f_elem.findall("./enumeratedValues/enumeratedValue"):
                    ev_val_str = _clean_text(ev, "value")
                    ev_name = _clean_text(ev, "name") or _clean_text(ev, "description")
                    if ev_val_str and ev_name:
                        try:
                            enums[_parse_int(ev_val_str)] = ev_name
                        except ValueError:
                            pass
                fields.append(
                    SvdField(
                        name=f_name,
                        lsb=lsb,
                        width=width,
                        access=f_access,
                        description=f_desc,
                        enumerated_values=enums,
                    )
                )
            fields.sort(key=lambda f: f.lsb, reverse=True)
            registers[r_name] = SvdRegister(
                peripheral=name,
                base_address=base_address,
                name=r_name,
                address_offset=r_offset,
                size=r_size,
                reset_value=r_reset,
                access=r_access,
                description=r_desc,
                fields=fields,
            )

        return SvdPeripheral(
            name=name,
            base_address=base_address,
            group_name=group_name,
            description=description,
            registers=registers,
        )

    def lookup_register(self, query: str, peripheral: str | None = None, limit: int = 10) -> list[dict]:
        """Look up registers matching query like 'TIM1_BDTR', 'TIM1->BDTR', or 'BDTR'."""
        norm = query.strip().upper().replace("->", "_").replace(".", "_")
        explicit_periph = peripheral.strip().upper() if peripheral else None

        # Split TIM1_BDTR -> (TIM1, BDTR) if prefix matches a known peripheral
        parsed_periph: str | None = explicit_periph
        parsed_reg: str = norm
        if not parsed_periph and "_" in norm:
            head, tail = norm.split("_", 1)
            if head in self.peripherals:
                parsed_periph = head
                parsed_reg = tail

        scored: list[tuple[int, SvdRegister]] = []
        for p_name, p_obj in self.peripherals.items():
            if parsed_periph and p_name.upper() != parsed_periph:
                continue
            for r_name, r_obj in p_obj.registers.items():
                full_upper = f"{p_name}_{r_name}".upper()
                r_upper = r_name.upper()
                score = 0
                if parsed_periph and r_upper == parsed_reg:
                    score = 100
                elif full_upper == norm:
                    score = 100
                elif r_upper == norm:
                    score = 90
                elif r_upper.startswith(parsed_reg) and parsed_reg:
                    score = 75
                elif parsed_reg and parsed_reg in r_upper:
                    score = 60
                elif norm in full_upper or norm in r_obj.description.upper():
                    score = 40
                else:
                    # Also match by bitfield name (e.g., "DTG")
                    if any(norm == f.name.upper() for f in r_obj.fields):
                        score = 55
                if score > 0:
                    scored.append((score, r_obj))

        scored.sort(key=lambda item: (-item[0], item[1].peripheral, item[1].address_offset))
        return [item[1].to_dict() for item in scored[:limit]]

    def decode_register_value(self, peripheral: str, register: str, raw_value: str | int) -> dict:
        """Decode a 32-bit hex/int register snapshot into individual bitfields."""
        p_key = peripheral.strip().upper()
        r_key = register.strip().upper()
        p_obj = next((p for k, p in self.peripherals.items() if k.upper() == p_key), None)
        if p_obj is None:
            raise KeyError(f"Peripheral '{peripheral}' not found in SVD '{self.device_name}'")
        r_obj = next((r for k, r in p_obj.registers.items() if k.upper() == r_key), None)
        if r_obj is None:
            raise KeyError(f"Register '{register}' not found on peripheral '{peripheral}'")

        val = raw_value if isinstance(raw_value, int) else _parse_int(str(raw_value))
        decoded_fields = []
        for f in r_obj.fields:
            field_val = (val & f.mask) >> f.lsb
            meaning = f.enumerated_values.get(field_val, "")
            decoded_fields.append(
                {
                    "name": f.name,
                    "bit_range": f.bit_range,
                    "value_dec": field_val,
                    "value_hex": f"0x{field_val:X}",
                    "value_bin": f"0b{field_val:0{f.width}b}",
                    "meaning": meaning,
                    "description": f.description,
                }
            )
        return {
            "device": self.device_name,
            "peripheral": p_obj.name,
            "register": r_obj.name,
            "absolute_address": f"0x{r_obj.absolute_address:08X}",
            "raw_hex": f"0x{val:08X}",
            "raw_bin": f"0b{val:032b}",
            "fields": decoded_fields,
        }
