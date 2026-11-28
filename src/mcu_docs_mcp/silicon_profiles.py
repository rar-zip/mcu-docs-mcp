"""Multi-family STM32 silicon clock limits and bus routing profiles."""

from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class SiliconProfile:
    family_prefix: str
    series_name: str
    max_sysclk_mhz: float
    max_hclk_mhz: float
    max_apb1_mhz: float
    max_apb2_mhz: float
    apb2_uarts: tuple[str, ...] = ("USART1", "USART6")
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "family_prefix": self.family_prefix,
            "series_name": self.series_name,
            "max_sysclk_mhz": self.max_sysclk_mhz,
            "max_hclk_mhz": self.max_hclk_mhz,
            "max_apb1_mhz": self.max_apb1_mhz,
            "max_apb2_mhz": self.max_apb2_mhz,
            "apb2_uarts": list(self.apb2_uarts),
            "notes": self.notes,
        }


_PROFILES: list[SiliconProfile] = [
    SiliconProfile("STM32F401", "STM32F401xB/C/D/E", 84.0, 84.0, 42.0, 84.0),
    SiliconProfile("STM32F411", "STM32F411xC/E", 100.0, 100.0, 50.0, 100.0),
    SiliconProfile("STM32F405", "STM32F405/415", 168.0, 168.0, 42.0, 84.0),
    SiliconProfile("STM32F407", "STM32F407/417", 168.0, 168.0, 42.0, 84.0),
    SiliconProfile("STM32F415", "STM32F405/415", 168.0, 168.0, 42.0, 84.0),
    SiliconProfile("STM32F417", "STM32F407/417", 168.0, 168.0, 42.0, 84.0),
    SiliconProfile("STM32F427", "STM32F427/437", 180.0, 180.0, 45.0, 90.0),
    SiliconProfile("STM32F429", "STM32F429/439", 180.0, 180.0, 45.0, 90.0),
    SiliconProfile("STM32F446", "STM32F446xC/E", 180.0, 180.0, 45.0, 90.0),
    SiliconProfile("STM32F0", "STM32F0xx", 48.0, 48.0, 48.0, 48.0, ("USART1", "USART6", "USART7", "USART8")),
    SiliconProfile("STM32F1", "STM32F10x", 72.0, 72.0, 36.0, 72.0, ("USART1",)),
    SiliconProfile("STM32F3", "STM32F3xx", 72.0, 72.0, 36.0, 72.0, ("USART1",)),
    SiliconProfile("STM32F4", "STM32F4xx", 168.0, 168.0, 42.0, 84.0),
    SiliconProfile("STM32F7", "STM32F7xx", 216.0, 216.0, 54.0, 108.0),
    SiliconProfile("STM32G0", "STM32G0xx", 64.0, 64.0, 64.0, 64.0, ("USART1",)),
    SiliconProfile("STM32G4", "STM32G4xx", 170.0, 170.0, 170.0, 170.0, ("USART1",)),
    SiliconProfile("STM32L4", "STM32L4xx", 80.0, 80.0, 80.0, 80.0, ("USART1",)),
    SiliconProfile("STM32H7", "STM32H7xx", 480.0, 240.0, 120.0, 120.0, ("USART1", "USART6")),
    SiliconProfile("STM32U5", "STM32U5xx", 160.0, 160.0, 160.0, 160.0, ("USART1",)),
]

_DEFAULT_PROFILE = SiliconProfile("STM32", "Generic STM32", 168.0, 168.0, 42.0, 84.0)


def resolve_silicon_profile(mcu_name: str | None) -> SiliconProfile:
    """Match an MCU part number or family string to its silicon bus limits."""
    if not mcu_name:
        return _DEFAULT_PROFILE
    norm = re.sub(r"[^A-Z0-9]", "", mcu_name.upper())
    # Match longest prefix first so STM32F429 beats STM32F4
    for prof in sorted(_PROFILES, key=lambda p: len(p.family_prefix), reverse=True):
        if norm.startswith(prof.family_prefix):
            return prof
    return _DEFAULT_PROFILE
