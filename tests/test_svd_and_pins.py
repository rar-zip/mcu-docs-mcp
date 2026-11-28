"""Tests for CMSIS-SVD register/bitfield lookup, hex decoding, and Pin AF lookup."""

from pathlib import Path

from mcu_docs_mcp.pin_af import PinDatabase
from mcu_docs_mcp.svd_index import SvdDatabase

DEMO_DIR = Path(__file__).resolve().parents[1] / "examples" / "stm32f407_motor_drive"


def test_svd_lookup_derived_and_decode():
    svd = SvdDatabase.from_file(DEMO_DIR / "svd" / "STM32F407_demo.svd")
    regs = svd.lookup_register("TIM1_BDTR")
    assert regs
    assert regs[0]["absolute_address"] == "0x40010044"

    # derivedFrom="TIM1" inheritance check on TIM8
    tim8_regs = svd.lookup_register("TIM8_BDTR")
    assert tim8_regs
    assert tim8_regs[0]["absolute_address"] == "0x40010444"

    decoded = svd.decode_register_value("TIM1", "BDTR", "0x00008022")
    fields = {f["name"]: f for f in decoded["fields"]}
    assert fields["MOE"]["value_dec"] == 1
    assert fields["DTG"]["value_hex"] == "0x22"


def test_pin_af_lookup_and_validation():
    pin_db = PinDatabase.from_xml(DEMO_DIR / "pin_db" / "STM32F407VGTx_pins.xml")
    res_pin = pin_db.lookup("PA9")
    assert res_pin["query_type"] == "pin"
    sigs = {s["signal"]: s["af"] for s in res_pin["pin"]["signals"]}
    assert sigs["USART1_TX"] == "AF7"
    assert sigs["TIM1_CH2"] == "AF1"

    ok, af = pin_db.supports_signal("PA9", "USART1_TX")
    assert ok and af == "AF7"

    bad, _ = pin_db.supports_signal("PA9", "SPI1_SCK")
    assert not bad
