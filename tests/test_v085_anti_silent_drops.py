"""v0.8.5 anti-silent-drop & boundary regression suite (NEW-05..NEW-08)."""

from __future__ import annotations

from pathlib import Path
import time

import pytest

from mcu_docs_mcp.auditor import audit_project
from mcu_docs_mcp.discovery import discover_project
from mcu_docs_mcp.parsing import (
    PathReason,
    expand_keil_path_vars,
    is_backup_or_copy_name,
    is_backup_or_copy_path,
    read_text_safe_ex,
)
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file


def _uv_xml(
    *,
    include_path: str = r".\\",
    files: list[str] | None = None,
    cpu: str = 'IRAM(0x20000000,0x5000) IROM(0x08000000,0x10000) CLOCK(8000000)',
    defines: str = "USE_STDPERIPH_DRIVER,STM32F10X_MD",
) -> str:
    fps = files if files is not None else [r".\main.c"]
    f_xml = "".join(
        f"<File><FileName>{Path(fp.replace('$', '_')).name}</FileName><FilePath>{fp}</FilePath></File>"
        for fp in fps
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Project><Targets><Target>
  <TargetName>Target 1</TargetName>
  <TargetOption>
    <TargetCommonOption><Device>STM32F103C8</Device><Cpu>{cpu}</Cpu><uAC6>0</uAC6></TargetCommonOption>
    <TargetArmAds>
      <ArmAdsMisc><useUlib>1</useUlib></ArmAdsMisc>
      <Cads><uC99>1</uC99><VariousControls>
        <Define>{defines}</Define>
        <IncludePath>{include_path}</IncludePath>
      </VariousControls></Cads>
    </TargetArmAds>
  </TargetOption>
  <Groups><Group><GroupName>User</GroupName><Files>{f_xml}</Files></Group></Groups>
</Target></Targets></Project>"""


# ---------------------------------------------------------------------------
# NEW-08: Explicit file + path mixed arguments must auto-pair, never silently degrade
# ---------------------------------------------------------------------------

def test_new08_ioc_plus_dir_and_uv_plus_dir_match_path_only(tmp_path: Path) -> None:
    d = tmp_path / "proj"
    d.mkdir()
    (d / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
    ioc = d / "car.ioc"
    ioc.write_text(
        "Mcu.Name=STM32F103C8Tx\nRCC.HSE_VALUE=25000000\nRCC.SYSCLKFreq_VALUE=72000000\n",
        encoding="utf-8",
    )
    uv = d / "Project.uvprojx"
    uv.write_text(_uv_xml(), encoding="utf-8")

    r_path = audit_project(path=d)
    r_ioc_path = audit_project(ioc_path=ioc, path=d)
    r_uv_path = audit_project(uvprojx_path=uv, path=d)
    r_ioc_uvfile = audit_project(ioc_path=ioc, path=uv)
    r_uv_iocfile = audit_project(uvprojx_path=uv, path=ioc)

    expected_codes = [f["code"] for f in r_path["findings"]]
    assert expected_codes == ["UV_XTAL_CLOCK_INCONSISTENT"]

    for rep in (r_ioc_path, r_uv_path, r_ioc_uvfile, r_uv_iocfile):
        assert rep["mode"] == "dual"
        assert [f["code"] for f in rep["findings"]] == expected_codes


def test_new08_mixed_cubemx_subdir_and_ambiguous_diagnostic(tmp_path: Path) -> None:
    # CubeMX subdir tie-breaker: ioc at root + two uvprojx (one in MDK-ARM, one elsewhere)
    d = tmp_path / "cubemx_mix"
    (d / "MDK-ARM").mkdir(parents=True)
    (d / "Other").mkdir(parents=True)
    ioc = d / "motor.ioc"
    ioc.write_text("Mcu.Name=STM32F407VGTx\nRCC.SYSCLKFreq_VALUE=168000000\n", encoding="utf-8")
    uv_mdk = d / "MDK-ARM" / "motor.uvprojx"
    uv_mdk.write_text(_uv_xml(), encoding="utf-8")
    (d / "Other" / "extra.uvprojx").write_text(_uv_xml(), encoding="utf-8")

    disc = discover_project(path=d, ioc_path=ioc)
    assert disc.mode == "dual"
    assert disc.uvprojx_path == uv_mdk.resolve()
    assert disc.pairing_tier == "explicit_with_paired"

    # Truly ambiguous partner -> keeps explicit side + emits DISCOVERY_PAIR_AMBIGUOUS diagnostic (never silent!)
    amb = tmp_path / "amb_mix"
    (amb / "sub1").mkdir(parents=True)
    (amb / "sub2").mkdir(parents=True)
    ioc2 = amb / "app.ioc"
    ioc2.write_text("Mcu.Name=STM32F103C8Tx\nRCC.SYSCLKFreq_VALUE=72000000\n", encoding="utf-8")
    (amb / "sub1" / "a.uvprojx").write_text(_uv_xml(), encoding="utf-8")
    (amb / "sub2" / "b.uvprojx").write_text(_uv_xml(), encoding="utf-8")

    rep_amb = audit_project(ioc_path=ioc2, path=amb)
    assert rep_amb["mode"] == "ioc_only"
    pair_diags = [x for x in rep_amb["diagnostics"] if x["code"] == "DISCOVERY_PAIR_AMBIGUOUS"]
    assert len(pair_diags) == 1
    assert len(pair_diags[0]["candidates"]) == 2


# ---------------------------------------------------------------------------
# NEW-07: Dual-window 4 MB read + SOURCE_FILE_TRUNCATED finding & fast tail detection
# ---------------------------------------------------------------------------

def test_new07_read_text_safe_ex_dual_window_utf8_safe(tmp_path: Path) -> None:
    f = tmp_path / "big_utf8.c"
    # Multi-byte Chinese characters across the tail seek boundary
    body = ("/* 中文注释 */\n" * 400_000) + "\nvoid tail_marker(void) {}\n"
    f.write_text(body, encoding="utf-8")

    res = read_text_safe_ex(f, max_bytes=100_000, head_bytes=60_000, tail_bytes=40_000)
    assert res.truncated is True
    assert res.total_bytes > 100_000
    assert res.read_bytes <= 100_000
    assert "void tail_marker(void)" in res.tail_text
    assert "void tail_marker(void)" in res.text


def test_new07_10mb_single_line_catches_tail_conflict_and_emits_truncated_warn(tmp_path: Path) -> None:
    d = tmp_path / "ten_mb"
    d.mkdir()
    (d / "main.c").write_bytes(b"/*" + b"A" * 10_000_000 + b"*/ GPIO_SetBits(GPIOB, GPIO_Pin_6);")
    (d / "stm32f10x.h").write_text("#define HSE_VALUE ((uint32_t)8000000)\n", encoding="utf-8")
    ioc = d / "car.ioc"
    ioc.write_text(
        "Mcu.Name=STM32F103C8Tx\nRCC.HSE_VALUE=8000000\nRCC.SYSCLKFreq_VALUE=72000000\nPB6.Signal=TIM4_CH1\n",
        encoding="utf-8",
    )
    uv = d / "Project.uvprojx"
    uv.write_text(_uv_xml(), encoding="utf-8")

    t0 = time.perf_counter()
    rep = audit_project(ioc, uv)
    dt_ms = (time.perf_counter() - t0) * 1000
    codes = {f["code"] for f in rep["findings"]}
    assert "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO" in codes
    assert "SOURCE_FILE_TRUNCATED" in codes
    assert any(diag["code"] == "SOURCE_FILE_TRUNCATED" for diag in rep["diagnostics"])
    assert dt_ms < 250.0, f"10 MB scan too slow: {dt_ms:.1f} ms"


def test_new07_2mb_file_not_truncated_under_4mb_cap(tmp_path: Path) -> None:
    d = tmp_path / "two_mb"
    d.mkdir()
    (d / "main.c").write_bytes(b"/*" + b"B" * 2_000_000 + b"*/ GPIO_SetBits(GPIOB, GPIO_Pin_6);")
    (d / "stm32f10x.h").write_text("#define HSE_VALUE ((uint32_t)8000000)\n", encoding="utf-8")
    ioc = d / "car.ioc"
    ioc.write_text(
        "Mcu.Name=STM32F103C8Tx\nRCC.HSE_VALUE=8000000\nRCC.SYSCLKFreq_VALUE=72000000\nPB6.Signal=TIM4_CH1\n",
        encoding="utf-8",
    )
    uv = d / "Project.uvprojx"
    uv.write_text(_uv_xml(), encoding="utf-8")

    rep = audit_project(ioc, uv)
    codes = {f["code"] for f in rep["findings"]}
    assert "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO" in codes
    assert "SOURCE_FILE_TRUNCATED" not in codes


# ---------------------------------------------------------------------------
# NEW-05: Old Keil 4 bracketless $PROJ_DIR$ & $TOOLS_DIR$ macros
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw,expect_exp,expect_unres",
    [
        (r"$PROJ_DIR$\main.c", "./main.c", []),
        (r"$ProjectDir$\User\app.c", "./User/app.c", []),
        (r"$proj_dir$\Inc", "./Inc", []),
        (r"$TOOLS_DIR$\ARM\INC", "$TOOLS_DIR$/ARM/INC", ["$TOOLS_DIR$"]),
        (r"$TOOLKIT_DIR$\inc", "$TOOLKIT_DIR$/inc", ["$TOOLKIT_DIR$"]),
    ],
)
def test_new05_old_keil4_bracketless_macros(raw: str, expect_exp: str, expect_unres: list[str]) -> None:
    exp, unres = expand_keil_path_vars(raw)
    assert exp.replace("\\", "/") == expect_exp
    assert unres == expect_unres


def test_new05_old_keil4_proj_dir_in_uvprojx_zero_false_pos_and_blocks_escape(tmp_path: Path) -> None:
    d = tmp_path / "keil4"
    d.mkdir()
    (d / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
    uv_ok = d / "K4.uvprojx"
    uv_ok.write_text(
        _uv_xml(include_path=r"$PROJ_DIR$;$TOOLS_DIR$\ARM\INC", files=[r"$PROJ_DIR$\main.c"]),
        encoding="utf-8",
    )
    rep = audit_project(uvprojx_path=uv_ok)
    codes = {f["code"] for f in rep["findings"]}
    assert "UV_BROKEN_FILE_REF" not in codes
    assert "UV_UNSAFE_PATH_TRAVERSAL" not in codes

    # Escape via $PROJ_DIR$\..\..\secret.c MUST STILL be blocked!
    uv_evil = d / "K4Evil.uvprojx"
    uv_evil.write_text(_uv_xml(files=[r"$PROJ_DIR$\..\..\secret.c"]), encoding="utf-8")
    parsed_evil = parse_uvprojx_file(uv_evil)
    assert parsed_evil["unsafe_path_details"][0]["reason"] == PathReason.PATH_OUTSIDE_PROJECT_ROOT.value


# ---------------------------------------------------------------------------
# NEW-06: Shared backup classifier including .orig / .rej / .bak*
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "name,expected",
    [
        ("main.orig", True),
        ("Project.uvprojx.orig", True),
        ("patch.rej", True),
        ("main.bak", True),
        ("main.bak2", True),
        ("main - Copy", True),
        ("main(副本)", True),
        ("Test(×)", True),
        ("old_main", True),
        ("main_backup", True),
        ("main", False),
        ("main 2", False),
        ("main_v1", False),
        ("photocopy.uvprojx", False),
    ],
)
def test_new06_shared_backup_classifier(name: str, expected: bool) -> None:
    assert is_backup_or_copy_name(name) is expected
    assert is_backup_or_copy_path(Path(name) / "Project.uvprojx") is expected
