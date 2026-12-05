"""CMSIS-SVD XML parser with <dim> array expansion, O(1) register lookup, address resolution & 32-bit hex decoder."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .parsing import parse_mcu_int

MAX_SVD_DIM = 4096


def _parse_int(value: str | None, default: int = 0) -> int:
    parsed = parse_mcu_int(value, default=default)
    return default if parsed is None else parsed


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
            a, b = int(m.group(1)), int(m.group(2))
            lsb, msb = min(a, b), max(a, b)
            return lsb, max(1, msb - lsb + 1)
    lsb_txt = _clean_text(field_elem, "lsb")
    msb_txt = _clean_text(field_elem, "msb")
    if lsb_txt and msb_txt:
        lsb_v = parse_mcu_int(lsb_txt, default=None)
        msb_v = parse_mcu_int(msb_txt, default=None)
        if lsb_v is not None and msb_v is not None:
            lsb, msb = min(max(0, lsb_v), max(0, msb_v)), max(max(0, lsb_v), max(0, msb_v))
            return lsb, max(1, msb - lsb + 1)
    offset = max(0, _parse_int(_clean_text(field_elem, "bitOffset"), 0))
    width = max(1, _parse_int(_clean_text(field_elem, "bitWidth"), 1))
    return offset, width


def _expand_dim_indices(dim: int, dim_index: str) -> list[str]:
    if dim <= 1:
        return [""]
    if dim_index:
        if "," in dim_index:
            parts = [p.strip() for p in dim_index.split(",") if p.strip()]
            if len(parts) == dim:
                return parts
        m = re.match(r"^(\d+)-(\d+)$", dim_index.strip())
        if m:
            start, end = int(m.group(1)), int(m.group(2))
            if end >= start and (end - start + 1) == dim:
                return [str(i) for i in range(start, end + 1)]
        m_alpha = re.match(r"^([A-Za-z])-([A-Za-z])$", dim_index.strip())
        if m_alpha:
            start_c, end_c = ord(m_alpha.group(1)), ord(m_alpha.group(2))
            if end_c >= start_c and (end_c - start_c + 1) == dim:
                return [chr(c) for c in range(start_c, end_c + 1)]
    return [str(i) for i in range(dim)]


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
    """In-memory CMSIS-SVD register and bitfield database with O(1) symbol & address indexes."""

    def __init__(
        self,
        device_name: str,
        peripherals: dict[str, SvdPeripheral],
        warnings: list[str] | None = None,
    ) -> None:
        self.device_name = device_name
        self.peripherals = peripherals
        self.warnings: list[str] = list(warnings or [])
        self._by_full_name: dict[str, SvdRegister] = {}
        self._by_reg_name: dict[str, list[SvdRegister]] = {}
        self._by_addr: dict[int, SvdRegister] = {}
        self._periph_ranges: list[tuple[int, int, SvdPeripheral]] = []
        self._build_indexes()

    def _build_indexes(self) -> None:
        for p_name, p_obj in self.peripherals.items():
            max_end = p_obj.base_address + 0x400
            for r_name, r_obj in p_obj.registers.items():
                self._by_full_name[f"{p_name}_{r_name}".upper()] = r_obj
                self._by_reg_name.setdefault(r_name.upper(), []).append(r_obj)
                self._by_addr[r_obj.absolute_address] = r_obj
                reg_end = r_obj.absolute_address + max(4, r_obj.size // 8)
                if reg_end > max_end:
                    max_end = reg_end
            self._periph_ranges.append((p_obj.base_address, max_end, p_obj))
        self._periph_ranges.sort(key=lambda item: item[0])

    @classmethod
    def from_file(cls, path: str | Path) -> "SvdDatabase":
        p = Path(path)
        if p.is_dir():
            raise IsADirectoryError(f"Expected CMSIS-SVD XML file, got directory: {p}")
        if not p.is_file():
            raise FileNotFoundError(f"CMSIS-SVD file not found: {p}")
        try:
            tree = ET.parse(str(p))
            root = tree.getroot()
        except ET.ParseError as err:
            raise ValueError(f"Corrupted or invalid CMSIS-SVD XML file '{p}': {err}") from err
        device_name = _clean_text(root, "name", p.stem)
        default_size = _parse_int(_clean_text(root, "size"), 32)
        default_reset = _parse_int(_clean_text(root, "resetValue"), 0)
        default_access = _clean_text(root, "access", "read-write")

        warnings: list[str] = []
        peripherals: dict[str, SvdPeripheral] = {}
        pending: list[ET.Element] = list(root.findall("./peripherals/peripheral"))

        # Multi-pass resolution to support multi-hop derivedFrom chains (C -> B -> A)
        while pending:
            next_pending: list[ET.Element] = []
            progressed = False
            for p_elem in pending:
                name = _clean_text(p_elem, "name")
                if not name:
                    continue
                derived_from = p_elem.attrib.get("derivedFrom")
                if derived_from and derived_from not in peripherals:
                    next_pending.append(p_elem)
                    continue
                peripherals[name] = cls._parse_peripheral(
                    p_elem, peripherals, default_size, default_reset, default_access, warnings
                )
                progressed = True
            if not progressed:
                for p_elem in next_pending:
                    name = _clean_text(p_elem, "name")
                    if name:
                        peripherals[name] = cls._parse_peripheral(
                            p_elem, peripherals, default_size, default_reset, default_access, warnings
                        )
                break
            pending = next_pending

        return cls(device_name=device_name, peripherals=peripherals, warnings=warnings)

    @staticmethod
    def _parse_peripheral(
        p_elem: ET.Element,
        existing: dict[str, SvdPeripheral],
        default_size: int,
        default_reset: int,
        default_access: str,
        warnings: list[str] | None = None,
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

        def _parse_container(container: ET.Element | None, prefix: str, offset_base: int) -> None:
            if container is None:
                return
            for child in container:
                tag = child.tag.split("}", 1)[-1]
                if tag == "register":
                    raw_name = _clean_text(child, "name")
                    if not raw_name:
                        continue
                    offset_raw = _clean_text(child, "addressOffset")
                    parsed_offset = parse_mcu_int(offset_raw, default=None)
                    if parsed_offset is None:
                        if warnings is not None:
                            warnings.append(
                                f"Skipped register '{name}.{prefix}{raw_name}': missing or invalid addressOffset ({offset_raw!r})."
                            )
                        continue
                    r_offset = offset_base + parsed_offset
                    r_size = _parse_int(_clean_text(child, "size"), p_size)
                    reset_raw = _clean_text(child, "resetValue")
                    parsed_reset = parse_mcu_int(reset_raw, default=None) if reset_raw else p_reset
                    if reset_raw and parsed_reset is None:
                        if warnings is not None:
                            warnings.append(
                                f"Register '{name}.{prefix}{raw_name}' has invalid resetValue ({reset_raw!r}); using default 0x{p_reset:X}."
                            )
                        r_reset = p_reset
                    else:
                        r_reset = p_reset if parsed_reset is None else parsed_reset
                    r_access = _clean_text(child, "access", p_access)
                    r_desc = _clean_text(child, "description")

                    fields: list[SvdField] = []
                    for f_elem in child.findall("./fields/field"):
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
                                ev_parsed = parse_mcu_int(ev_val_str, default=None)
                                if ev_parsed is not None:
                                    enums[ev_parsed] = ev_name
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

                    dim = _parse_int(_clean_text(child, "dim"), 0)
                    if dim > MAX_SVD_DIM:
                        if warnings is not None:
                            warnings.append(
                                f"Capped register '{name}.{prefix}{raw_name}' dim={dim} to {MAX_SVD_DIM}."
                            )
                        dim = MAX_SVD_DIM
                    if dim > 1:
                        dim_inc = _parse_int(_clean_text(child, "dimIncrement"), max(4, r_size // 8))
                        dim_idx = _clean_text(child, "dimIndex")
                        for i, idx_str in enumerate(_expand_dim_indices(dim, dim_idx)):
                            base_reg_name = raw_name.replace("%s", idx_str) if "%s" in raw_name else f"{raw_name}{idx_str}"
                            full_r_name = f"{prefix}{base_reg_name}"
                            registers[full_r_name] = SvdRegister(
                                peripheral=name,
                                base_address=base_address,
                                name=full_r_name,
                                address_offset=r_offset + i * dim_inc,
                                size=r_size,
                                reset_value=r_reset,
                                access=r_access,
                                description=r_desc,
                                fields=list(fields),
                            )
                    else:
                        full_r_name = f"{prefix}{raw_name}"
                        registers[full_r_name] = SvdRegister(
                            peripheral=name,
                            base_address=base_address,
                            name=full_r_name,
                            address_offset=r_offset,
                            size=r_size,
                            reset_value=r_reset,
                            access=r_access,
                            description=r_desc,
                            fields=fields,
                        )
                elif tag == "cluster":
                    c_raw = _clean_text(child, "name")
                    c_off_raw = _clean_text(child, "addressOffset")
                    c_off_parsed = parse_mcu_int(c_off_raw, default=None)
                    if c_off_parsed is None:
                        if warnings is not None:
                            warnings.append(
                                f"Skipped cluster '{name}.{prefix}{c_raw}': missing or invalid addressOffset ({c_off_raw!r})."
                            )
                        continue
                    c_off = offset_base + c_off_parsed
                    c_dim = _parse_int(_clean_text(child, "dim"), 0)
                    if c_dim > MAX_SVD_DIM:
                        if warnings is not None:
                            warnings.append(
                                f"Capped cluster '{name}.{prefix}{c_raw}' dim={c_dim} to {MAX_SVD_DIM}."
                            )
                        c_dim = MAX_SVD_DIM
                    if c_dim > 1:
                        c_inc = _parse_int(_clean_text(child, "dimIncrement"), 4)
                        c_idx = _clean_text(child, "dimIndex")
                        for i, idx_str in enumerate(_expand_dim_indices(c_dim, c_idx)):
                            c_name = c_raw.replace("%s", idx_str) if "%s" in c_raw else f"{c_raw}{idx_str}"
                            _parse_container(child, f"{prefix}{c_name}_" if c_name else prefix, c_off + i * c_inc)
                    else:
                        _parse_container(child, f"{prefix}{c_raw}_" if c_raw else prefix, c_off)

        _parse_container(p_elem.find("./registers"), "", 0)

        return SvdPeripheral(
            name=name,
            base_address=base_address,
            group_name=group_name,
            description=description,
            registers=registers,
        )

    def resolve_address(self, addr: int | str) -> dict | None:
        """Resolve a 32-bit memory address (e.g. '0x40010044') to its exact SVD register or peripheral."""
        target = addr if isinstance(addr, int) else parse_mcu_int(str(addr), default=None, prefer_hex=True)
        if target is None:
            return None

        exact = self._by_addr.get(target)
        if exact is not None:
            return {
                "match_type": "register",
                "address": f"0x{target:08X}",
                "peripheral": exact.peripheral,
                "register": exact.name,
                "full_name": f"{exact.peripheral}_{exact.name}",
                "offset": f"0x{exact.address_offset:04X}",
                "register_info": exact.to_dict(),
            }

        for base, end, p_obj in self._periph_ranges:
            if base <= target < end:
                return {
                    "match_type": "peripheral_range",
                    "address": f"0x{target:08X}",
                    "peripheral": p_obj.name,
                    "register": None,
                    "full_name": p_obj.name,
                    "offset": f"0x{target - base:04X}",
                    "register_info": None,
                }
        return None

    def lookup_register(self, query: str, peripheral: str | None = None, limit: int = 10) -> list[dict]:
        """Look up registers by symbol ('TIM1_BDTR', 'TIM1->BDTR', 'BDTR') or memory address ('0x40010044')."""
        q_raw = query.strip()
        if q_raw.lower().startswith("0x"):
            resolved = self.resolve_address(q_raw)
            if resolved and resolved.get("register_info"):
                return [resolved["register_info"]]
            if resolved and resolved.get("peripheral"):
                p_obj = self.peripherals.get(resolved["peripheral"])
                if p_obj:
                    return [r.to_dict() for r in list(p_obj.registers.values())[:limit]]
            return []

        norm = q_raw.upper().replace("->", "_").replace(".", "_")
        explicit_periph = peripheral.strip().upper() if peripheral else None

        # O(1) exact full-name fast path
        if not explicit_periph and norm in self._by_full_name:
            return [self._by_full_name[norm].to_dict()]
        if explicit_periph and f"{explicit_periph}_{norm}" in self._by_full_name:
            return [self._by_full_name[f"{explicit_periph}_{norm}"].to_dict()]
        if not explicit_periph and norm in self._by_reg_name:
            exact_list = sorted(self._by_reg_name[norm], key=lambda r: (r.peripheral, r.address_offset))
            return [r.to_dict() for r in exact_list[:limit]]

        parsed_periph: str | None = explicit_periph
        parsed_reg: str = norm
        if not parsed_periph and "_" in norm:
            head, tail = norm.split("_", 1)
            if any(k.upper() == head for k in self.peripherals):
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

        val = raw_value if (isinstance(raw_value, int) and not isinstance(raw_value, bool)) else parse_mcu_int(str(raw_value), default=None, prefer_hex=True, strict=True)
        max_val = (1 << max(32, r_obj.size)) - 1
        if val is None or not (0 <= val <= max_val):
            raise ValueError(f"Register value must be in 0..0x{max_val:X} (got {raw_value!r})")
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
