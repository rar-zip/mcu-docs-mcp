"""STM32_open_pin_data XML parser for alternate-function (GPIO_AF) lookup and conflict checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .parsing import safe_parse_xml


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _extract_af_code(raw: str) -> str:
    m = re.search(r"GPIO_AF(\d+)", raw)
    if m:
        return f"AF{m.group(1)}"
    m2 = re.search(r"AF(\d+)", raw)
    if m2:
        return f"AF{m2.group(1)}"
    return raw.strip()


@dataclass
class PinSignalEntry:
    signal: str
    af: str = ""
    af_macro: str = ""
    iomodes: str = ""

    def to_dict(self) -> dict:
        return {
            "signal": self.signal,
            "af": self.af,
            "af_macro": self.af_macro,
            "iomodes": self.iomodes,
        }


@dataclass
class PinEntry:
    name: str
    position: str
    pin_type: str
    signals: list[PinSignalEntry] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "pin": self.name,
            "position": self.position,
            "type": self.pin_type,
            "signals": [s.to_dict() for s in self.signals],
        }


_RE_BASE_PIN = re.compile(r"^(P[A-K]\d+)")


def _normalize_base_pin(name: str) -> str:
    upper = name.strip().upper()
    m = _RE_BASE_PIN.match(upper)
    return m.group(1) if m else upper.split("-", 1)[0].split(" ", 1)[0].strip()


class PinDatabase:
    """In-memory pinout and alternate-function mapping database parsed from CubeMX MCU XML."""

    def __init__(
        self,
        mcu_name: str,
        family: str,
        package: str,
        pins: dict[str, PinEntry],
        warnings: list[str] | None = None,
    ) -> None:
        self.mcu_name = mcu_name
        self.family = family
        self.package = package
        self.pins = pins
        self.warnings: list[str] = list(warnings or [])
        self._by_exact: dict[str, PinEntry] = {}
        self._by_base: dict[str, PinEntry] = {}
        for k, entry in pins.items():
            ku = k.strip().upper()
            self._by_exact[ku] = entry
            self._by_base.setdefault(_normalize_base_pin(ku), entry)

    @classmethod
    def from_xml(cls, path: str | Path) -> "PinDatabase":
        p = Path(path)
        if p.is_dir():
            raise IsADirectoryError(f"Expected STM32 Pin XML file, got directory: {p}")
        if not p.is_file():
            raise FileNotFoundError(f"STM32 Pin XML file not found: {p}")
        try:
            root = safe_parse_xml(p)
        except ET.ParseError as err:
            raise ValueError(f"Corrupted or invalid STM32 Pin XML file '{p}': {err}") from err
        mcu_name = root.attrib.get("RefName", p.stem)
        family = root.attrib.get("Family", "")
        package = root.attrib.get("Package", "")

        def _extract_pins(elems) -> dict[str, PinEntry]:
            out: dict[str, PinEntry] = {}
            for elem in elems:
                if _strip_ns(elem.tag) != "Pin":
                    continue
                pin_name = elem.attrib.get("Name", "").strip()
                if not pin_name:
                    continue
                position = elem.attrib.get("Position", "")
                pin_type = elem.attrib.get("Type", "")

                signals: list[PinSignalEntry] = []
                for child in elem:
                    if _strip_ns(child.tag) != "Signal":
                        continue
                    sig_name = child.attrib.get("Name", "").strip()
                    if not sig_name:
                        continue
                    af_macro = child.attrib.get("GPIO_AF", "")
                    iomodes = child.attrib.get("IOModes", "")
                    for sub in child:
                        if _strip_ns(sub.tag) == "SpecificParameter" and sub.attrib.get("Name") == "GPIO_AF":
                            pv = next((c for c in sub if _strip_ns(c.tag) == "PossibleValue" and c.text), None)
                            if pv is not None and pv.text:
                                af_macro = pv.text.strip()
                    af_code = _extract_af_code(af_macro) if af_macro else ""
                    signals.append(
                        PinSignalEntry(
                            signal=sig_name,
                            af=af_code,
                            af_macro=af_macro,
                            iomodes=iomodes,
                        )
                    )

                out[pin_name] = PinEntry(
                    name=pin_name,
                    position=position,
                    pin_type=pin_type,
                    signals=signals,
                )
            return out

        warnings: list[str] = []
        pins = _extract_pins(root)
        if not pins:
            pins = _extract_pins(root.iter())
            if pins:
                warnings.append(
                    f"Pin XML '{p.name}' wrapped <Pin> elements inside nested container(s) rather than direct <Mcu> children; parsed {len(pins)} pins via fallback."
                )
        if not pins:
            raise ValueError(f"No <Pin> elements found in pin XML: {p}")

        return cls(mcu_name=mcu_name, family=family, package=package, pins=pins, warnings=warnings)

    def _find_pin(self, pin_name: str) -> PinEntry | None:
        key = pin_name.strip().upper()
        return self._by_exact.get(key) or self._by_base.get(_normalize_base_pin(key))

    def supports_signal(self, pin_name: str, signal_name: str) -> tuple[bool, str]:
        """Check whether `pin_name` supports `signal_name` (normalizing CubeMX pin suffixes)."""
        pin = self._find_pin(pin_name)
        if pin is None:
            return True, ""
        if signal_name in {"GPIO_Output", "GPIO_Input", "GPIO_Analog"} or signal_name.startswith("GPIO_EXTI"):
            return True, ""
        sig_u = signal_name.upper()
        for sig in pin.signals:
            if sig.signal.upper() == sig_u:
                return True, sig.af or sig.af_macro
        return False, ""

    def lookup(self, query: str, limit: int = 20) -> dict:
        """Look up by pin name (e.g. 'PA9', 'PA13 (JTMS-SWDIO)') or signal/peripheral (e.g. 'TIM1_CH2', 'USART1')."""
        limit = max(1, int(limit)) if isinstance(limit, int) and not isinstance(limit, bool) else 20
        q = query.strip().upper()
        exact_pin = self._find_pin(q)
        if exact_pin is not None:
            return {
                "mcu": self.mcu_name,
                "package": self.package,
                "query_type": "pin",
                "pin": exact_pin.to_dict(),
                "matches": [],
            }

        # Signal / peripheral search across all pins
        matches: list[dict] = []
        for pin in self.pins.values():
            for sig in pin.signals:
                if q in sig.signal.upper() or (sig.af and q == sig.af.upper()):
                    matches.append(
                        {
                            "pin": pin.name,
                            "position": pin.position,
                            "signal": sig.signal,
                            "af": sig.af,
                            "af_macro": sig.af_macro,
                        }
                    )
        return {
            "mcu": self.mcu_name,
            "package": self.package,
            "query_type": "signal",
            "query": query,
            "pin": None,
            "matches": matches[:limit],
        }
