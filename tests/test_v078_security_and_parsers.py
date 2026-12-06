"""v0.7.8 Track A regression tests (T-01..T-05 / N-01..N-07 security & parser tightening)."""

from __future__ import annotations

import os
from pathlib import Path
import time

import pytest

from mcu_docs_mcp.fetcher import fetch_stm32_open_data
from mcu_docs_mcp.parsing import parse_freq_hz, parse_mcu_int, resolve_safe_path
from mcu_docs_mcp.svd_index import SvdDatabase
from mcu_docs_mcp.uvprojx_parser import infer_uvprojx_project_root, parse_uvprojx_file


# ---------------------------------------------------------------------------
# T-01 (N-01 / BUG-12): Strict root-containment whitelist in resolve_safe_path
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "evil_rel",
    [
        r"..\User\main.c",
        r"..\..\MyOtherProject\secret.c",
        r"..",
        r"../",
        r"..\..\AppData\Roaming\x.c",
        r"..\..\..\Windows\win.ini",
        r"..\..\..\..\..\..\etc\passwd",
        r"C:\Windows\System32\drivers\etc\hosts",
        r"\\attacker\share\evil.c",
        "C:relative_drive.c",
        "User/main.c:hidden_ads",
        "User/main.c\x00.h",
        ".",
    ],
)
def test_t01_resolve_safe_path_rejects_all_root_escapes(tmp_path: Path, evil_rel: str) -> None:
    proj = tmp_path / "MyProject"
    proj.mkdir()
    resolved, reason = resolve_safe_path(proj, evil_rel)
    assert resolved is None, f"Must reject {evil_rel!r}, got {resolved}"
    assert reason is not None


def test_t01_resolve_safe_path_allows_in_root_and_cubemx_root_dir(tmp_path: Path) -> None:
    root = tmp_path / "CubeProj"
    mdk = root / "MDK-ARM"
    core = root / "Core" / "Src"
    mdk.mkdir(parents=True)
    core.mkdir(parents=True)
    (core / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")

    # Normalized internal traversal stays inside root
    p1, r1 = resolve_safe_path(root, r"Core\Src\..\Src\main.c")
    assert r1 is None and p1 == (core / "main.c").resolve()

    # "." is blocked by default for file paths, allowed only when allow_root=True (IncludePath)
    p_dot, r_dot = resolve_safe_path(root, ".")
    assert p_dot is None and r_dot == "PATH_IS_ROOT_DIR"
    p_inc, r_inc = resolve_safe_path(root, ".", allow_root=True)
    assert r_inc is None and p_inc == root.resolve()

    # CubeMX MDK-ARM -> ../Core/Src/main.c allowed when root_dir=root
    p_cm, r_cm = resolve_safe_path(mdk, "../Core/Src/main.c", root_dir=root)
    assert r_cm is None and p_cm == (core / "main.c").resolve()

    # Escaping CubeMX root is still strictly blocked
    p_esc, r_esc = resolve_safe_path(mdk, "../../OtherProj/secret.c", root_dir=root)
    assert p_esc is None and r_esc == "PATH_OUTSIDE_PROJECT_ROOT"


def test_t01_uvprojx_cubemx_root_inference_zero_false_positives(tmp_path: Path) -> None:
    root = tmp_path / "MotorCtrl"
    (root / "MDK-ARM").mkdir(parents=True)
    (root / "Core" / "Src").mkdir(parents=True)
    (root / "Core" / "Inc").mkdir(parents=True)
    (root / "MotorCtrl.ioc").write_text("Mcu.UserName=STM32F407VGTx\n", encoding="utf-8")

    uv = root / "MDK-ARM" / "MotorCtrl.uvprojx"
    uv.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<Project><Targets><Target>
  <TargetName>MotorCtrl</TargetName>
  <TargetOption>
    <TargetCommonOption><Device>STM32F407VGTx</Device></TargetCommonOption>
    <TargetArmAds><Cads><VariousControls>
      <IncludePath>.;../Core/Inc;../../Outside/Inc</IncludePath>
    </VariousControls></Cads></TargetArmAds>
  </TargetOption>
  <Groups><Group><GroupName>App</GroupName><Files>
    <File><FilePath>../Core/Src/main.c</FilePath></File>
    <File><FilePath>../../OtherProj/secret.c</FilePath></File>
  </Files></Group></Groups>
</Target></Targets></Project>""",
        encoding="utf-8",
    )
    assert infer_uvprojx_project_root(uv) == root.resolve()
    parsed = parse_uvprojx_file(uv)
    # Legitimate CubeMX paths are NOT flagged
    assert "../Core/Src/main.c" not in parsed["unsafe_paths"]
    assert "../Core/Inc" not in parsed["unsafe_paths"]
    assert "." not in parsed["unsafe_paths"]
    # Escapes outside CubeMX root ARE flagged
    assert "../../OtherProj/secret.c" in parsed["unsafe_paths"]
    assert "../../Outside/Inc" in parsed["unsafe_paths"]


def test_t01_symlink_escape_outside_root(tmp_path: Path) -> None:
    import subprocess
    import sys

    proj = tmp_path / "Proj"
    proj.mkdir()
    outside = tmp_path / "OutsideSecret"
    outside.mkdir()
    secret = outside / "secret.c"
    secret.write_text("/* secret */\n", encoding="utf-8")

    link = proj / "linked_secret.c"
    try:
        os.symlink(secret, link)
        target_rel = "linked_secret.c"
    except OSError:
        if sys.platform == "win32":
            # Windows without admin privilege still supports NTFS directory junctions via mklink /J
            junc = proj / "linked_dir"
            cp = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(junc), str(outside)],
                capture_output=True,
                text=True,
            )
            if cp.returncode != 0:
                pytest.skip("OS does not permit creating symlinks or NTFS junctions")
            target_rel = "linked_dir/secret.c"
        else:
            pytest.skip("OS does not permit creating symlinks without elevated privilege")

    # Verify BOTH slow path and batched fast path catch the symlink/junction escape identically
    p_slow, r_slow = resolve_safe_path(proj, target_rel)
    p_fast, r_fast = resolve_safe_path(proj, target_rel, _verified_dirs=set())
    assert p_slow is None and p_fast is None
    assert r_slow == "SYMLINK_ESCAPE_OUTSIDE_ROOT"
    assert r_fast == r_slow


# ---------------------------------------------------------------------------
# T-02 (N-02) & T-05 (N-06): Scientific notation rejection & ASCII-only digits
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sci", ["1e5", "8e6", "3e8", "1E6", "25e3", "-1e5"])
def test_t02_parse_mcu_int_rejects_scientific_notation_as_hex(sci: str) -> None:
    assert parse_mcu_int(sci, default=None) is None
    with pytest.raises(ValueError):
        parse_mcu_int(sci, strict=True)


def test_t02_parse_mcu_int_keeps_valid_hex_and_leading_zero() -> None:
    assert parse_mcu_int("0x1e5") == 0x1E5
    assert parse_mcu_int("00000010") == 0x10
    assert parse_mcu_int("00008200") == 0x8200
    assert parse_mcu_int("deadbeef") == 0xDEADBEEF
    assert parse_mcu_int("8a00") == 0x8A00
    assert parse_mcu_int("40000000") == 40000000
    assert parse_mcu_int("40000000", prefer_hex=True) == 0x40000000
    assert parse_mcu_int("1e500000", prefer_hex=True) == 0x1E500000


@pytest.mark.parametrize("fullwidth", ["１２３", "０x10", "００１０", "＋１２", "－５", "７２"])
def test_t05_parse_mcu_int_rejects_non_ascii_digits(fullwidth: str) -> None:
    assert parse_mcu_int(fullwidth, default=None) is None
    with pytest.raises(ValueError):
        parse_mcu_int(fullwidth, strict=True)


@pytest.mark.parametrize("fw_freq", ["７２MHz", "８,０００,０００", "１６８００００００"])
def test_t05_parse_freq_hz_rejects_non_ascii_digits(fw_freq: str) -> None:
    val, note = parse_freq_hz(fw_freq)
    assert val is None and note == "INVALID_NUMERIC"


def test_t02_parse_mcu_int_100k_leading_zeros_no_dos() -> None:
    t0 = time.perf_counter()
    assert parse_mcu_int("0" * 100_000 + "10") == 0x10
    assert parse_mcu_int("0" * 100_000) == 0
    assert (time.perf_counter() - t0) < 0.5


# ---------------------------------------------------------------------------
# T-03 (N-03 / N-04 / N-07 / BUG-08): SVD structured diagnostics & None values
# ---------------------------------------------------------------------------

def test_t03_svd_diagnostics_invalid_reset_missing_and_negative_offset(tmp_path: Path) -> None:
    svd_xml = """<?xml version="1.0" encoding="utf-8"?>
<device>
  <name>SVD_DIAG_TEST</name>
  <peripherals>
    <peripheral>
      <name>TIM1</name>
      <baseAddress>0x40012C00</baseAddress>
      <registers>
        <register>
          <name>R1_BAD_RESET</name>
          <addressOffset>0x00</addressOffset>
          <size>32</size>
          <resetValue>zzz</resetValue>
        </register>
        <register>
          <name>R2_NO_OFFSET</name>
          <size>32</size>
          <resetValue>0x0</resetValue>
        </register>
        <register>
          <name>R3_NEG_OFFSET</name>
          <addressOffset>-0x10</addressOffset>
          <size>32</size>
          <resetValue>0x0</resetValue>
        </register>
        <register>
          <name>R4_NEG_DIM</name>
          <addressOffset>0x20</addressOffset>
          <dim>-4</dim>
          <dimIncrement>-4</dimIncrement>
        </register>
      </registers>
    </peripheral>
  </peripherals>
</device>
"""
    f = tmp_path / "diag.svd"
    f.write_text(svd_xml, encoding="utf-8")
    db = SvdDatabase.from_file(f)

    regs = db.peripherals["TIM1"].registers
    # All registers preserved (not silently dropped)
    assert {"R1_BAD_RESET", "R2_NO_OFFSET", "R3_NEG_OFFSET", "R4_NEG_DIM"}.issubset(regs.keys())

    # N-03: invalid resetValue must be None, NOT silently 0!
    r1 = regs["R1_BAD_RESET"]
    assert r1.reset_value is None
    assert r1.to_dict()["reset_value"] is None
    assert len(r1.warnings) >= 1

    # N-04: missing addressOffset -> None, excluded from _by_addr, never collides with 0x0
    r2 = regs["R2_NO_OFFSET"]
    assert r2.address_offset is None
    assert r2.absolute_address is None
    assert r2.to_dict()["address_offset"] is None
    assert r2.to_dict()["absolute_address"] is None

    # N-07: negative addressOffset -> rejected (None), excluded from _by_addr
    r3 = regs["R3_NEG_OFFSET"]
    assert r3.address_offset is None
    assert r3.absolute_address is None

    # Address 0x40012C00 resolves cleanly to R1_BAD_RESET, not R2 or R3
    resolved = db.resolve_address(0x40012C00)
    assert resolved is not None and resolved["register"] == "R1_BAD_RESET"
    assert db.resolve_address(0x40012C00 - 0x10) is None

    # Structured diagnostics carry exact codes
    codes = {d["code"] for d in db.diagnostics}
    assert "SVD_INVALID_NUMERIC" in codes
    assert "SVD_MISSING_OFFSET" in codes
    assert "SVD_NEGATIVE_OFFSET" in codes

    # Lookup & decode tolerate address_offset=None cleanly without TypeError
    hits = db.lookup_register("R2_NO_OFFSET")
    assert len(hits) == 1 and hits[0]["address_offset"] is None and hits[0]["warnings"]
    decoded = db.decode_register_value("TIM1", "R2_NO_OFFSET", "0x1234")
    assert decoded["absolute_address"] is None and decoded["raw_hex"] == "0x00001234"


# ---------------------------------------------------------------------------
# T-04 (N-05): Empty mcu_query short-circuit with zero HTTP requests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_query",
    ["", "   ", "???", "A" * 200, "../../etc/passwd", "https://evil.example/a.svd"],
)
def test_t04_fetcher_empty_or_invalid_query_makes_zero_http_calls(tmp_path: Path, bad_query: str) -> None:
    calls: list[str] = []

    def fail_http(url: str) -> bytes:
        calls.append(url)
        raise AssertionError(f"Should not issue HTTP call for {bad_query!r}: {url}")

    res = fetch_stm32_open_data(bad_query, tmp_path / "cache", http_get=fail_http)
    assert calls == []
    assert res["pin_xml"] is None
    assert res["svd_file"] is None
    assert len(res["errors"]) >= 1
