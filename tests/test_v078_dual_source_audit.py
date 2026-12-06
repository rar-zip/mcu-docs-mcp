"""v0.7.8 Track B comprehensive test suite: discovery, ProjectIR, source_scanner, 9 UV_* rules, 3 cross rules & entrypoints."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcu_docs_mcp.auditor import AmbiguousProjectError, audit_project
from mcu_docs_mcp.cli import main as cli_main
from mcu_docs_mcp.discovery import discover_project
from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.project_ir import ProjectIR
from mcu_docs_mcp.source_scanner import strip_c_comments_and_strings
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


def _make_uvprojx(
    *,
    target_name: str = "Target 1",
    device: str = "STM32F103C8",
    cpu: str = 'IRAM(0x20000000,0x5000) IROM(0x08000000,0x10000) CPUTYPE("Cortex-M3") CLOCK(8000000) ELITTLE',
    defines: str = "USE_STDPERIPH_DRIVER,STM32F10X_MD",
    includes: str = r".\Start;.\User;.\Hardware",
    files: list[tuple[str, str]] | None = None,
    c99: int = 1,
    ac6: int = 0,
    microlib: int = 1,
    misc_controls: str = "",
    ocm_irom: tuple[str, str] | None = None,
    ocm_iram: tuple[str, str] | None = None,
    extra_target_xml: str = "",
) -> str:
    file_entries = files if files is not None else [("User", r".\User\main.c"), ("Start", r".\Start\startup_stm32f10x_md.s")]
    groups_map: dict[str, list[str]] = {}
    for g, fp in file_entries:
        groups_map.setdefault(g, []).append(fp)
    groups_xml = []
    for g, fps in groups_map.items():
        f_xml = "".join(f"<File><FileName>{Path(fp).name}</FileName><FilePath>{fp}</FilePath></File>" for fp in fps)
        groups_xml.append(f"<Group><GroupName>{g}</GroupName><Files>{f_xml}</Files></Group>")

    ocm_xml = ""
    if ocm_irom or ocm_iram:
        r4 = (
            f"<OCR_RVCT4><StartAddress>{ocm_irom[0]}</StartAddress><Size>{ocm_irom[1]}</Size></OCR_RVCT4>"
            if ocm_irom
            else ""
        )
        r9 = (
            f"<OCR_RVCT9><StartAddress>{ocm_iram[0]}</StartAddress><Size>{ocm_iram[1]}</Size></OCR_RVCT9>"
            if ocm_iram
            else ""
        )
        ocm_xml = f"<OnChipMemories>{r4}{r9}</OnChipMemories>"

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Project><Targets>
  <Target>
    <TargetName>{target_name}</TargetName>
    <TargetOption>
      <TargetCommonOption>
        <Device>{device}</Device>
        <Vendor>STMicroelectronics</Vendor>
        <OutputName>app</OutputName>
        <Cpu>{cpu}</Cpu>
        <uAC6>{ac6}</uAC6>
        <pCCUsed>5060750::V5.06 update 6::ARMCC</pCCUsed>
      </TargetCommonOption>
      <TargetArmAds>
        <ArmAdsMisc>
          <useUlib>{microlib}</useUlib>
          {ocm_xml}
        </ArmAdsMisc>
        <Cads>
          <Optim>1</Optim>
          <uC99>{c99}</uC99>
          <VariousControls>
            <Define>{defines}</Define>
            <IncludePath>{includes}</IncludePath>
            <MiscControls>{misc_controls}</MiscControls>
          </VariousControls>
        </Cads>
        <LDads><ScatterFile></ScatterFile></LDads>
      </TargetArmAds>
    </TargetOption>
    <Groups>{"".join(groups_xml)}</Groups>
  </Target>
  {extra_target_xml}
</Targets></Project>"""


def _scaffold_basic_keil(root: Path, **uv_kwargs) -> Path:
    (root / "Start").mkdir(parents=True, exist_ok=True)
    (root / "User").mkdir(parents=True, exist_ok=True)
    (root / "Hardware").mkdir(parents=True, exist_ok=True)
    (root / "Start" / "startup_stm32f10x_md.s").write_text("; startup\n", encoding="utf-8")
    (root / "Start" / "stm32f10x.h").write_text(
        "#if !defined HSE_VALUE\n"
        " #ifdef STM32F10X_CL\n"
        "  #define HSE_VALUE ((uint32_t)25000000)\n"
        " #else\n"
        "  #define HSE_VALUE ((uint32_t)8000000)\n"
        " #endif\n"
        "#endif\n",
        encoding="utf-8",
    )
    (root / "User" / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
    uv_file = root / "Project.uvprojx"
    uv_file.write_text(_make_uvprojx(**uv_kwargs), encoding="utf-8")
    return uv_file


# ---------------------------------------------------------------------------
# 1. Discovery & 4-tier pairing + AmbiguousProjectError
# ---------------------------------------------------------------------------

def test_discovery_single_file_validation_and_4_tiers(tmp_path: Path) -> None:
    bad = tmp_path / "notes.txt"
    bad.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported project file"):
        discover_project(path=bad)

    # P1: same_dir
    d1 = tmp_path / "p1"
    d1.mkdir()
    (d1 / "app.ioc").write_text("Mcu.Name=STM32F103C8Tx\n", encoding="utf-8")
    (d1 / "app.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
    r1 = discover_project(path=d1)
    assert r1.mode == "dual" and r1.pairing_tier == "same_dir"

    # P2: CubeMX MDK-ARM subdir
    d2 = tmp_path / "p2"
    (d2 / "MDK-ARM").mkdir(parents=True)
    (d2 / "motor.ioc").write_text("Mcu.Name=STM32F407VGTx\n", encoding="utf-8")
    (d2 / "MDK-ARM" / "motor.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
    r2 = discover_project(path=d2)
    assert r2.mode == "dual" and r2.pairing_tier == "cubemx_subdir"
    assert r2.project_root == d2.resolve()

    # P4: unique_single (uv-only) + copy/backup filtering
    d3 = tmp_path / "p3"
    (d3 / "Backup_old").mkdir(parents=True)
    (d3 / "Objects").mkdir(parents=True)
    (d3 / "real.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
    (d3 / "real_副本.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
    (d3 / "Backup_old" / "old.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
    (d3 / "Objects" / "ignored.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
    r3 = discover_project(path=d3)
    assert r3.mode == "uv_only" and r3.uvprojx_path == (d3 / "real.uvprojx").resolve()
    assert len(r3.ignored_copies) == 2  # real_副本.uvprojx + Backup_old/old.uvprojx (Objects pruned)

    # Multi-project raises AmbiguousProjectError
    d4 = tmp_path / "multi"
    (d4 / "subA").mkdir(parents=True)
    (d4 / "subB").mkdir(parents=True)
    (d4 / "subA" / "a.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
    (d4 / "subB" / "b.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
    with pytest.raises(AmbiguousProjectError) as exc_info:
        discover_project(path=d4)
    assert len(exc_info.value.uvprojx_candidates) == 2
    assert exc_info.value.to_dict()["error"] == "AMBIGUOUS_PROJECT"


# ---------------------------------------------------------------------------
# 2. ProjectIR authority order & uvprojx parser upgrades
# ---------------------------------------------------------------------------

def test_project_ir_fact_authority_and_conflict_merging(tmp_path: Path) -> None:
    ir = ProjectIR(project_root=tmp_path, mode="dual")
    f1 = ir.put(ir.clocks, "hse_hz", 8_000_000, origin="uvprojx", locator="uv:Define")
    assert f1.origin == "uvprojx" and f1.status == "ok"

    # Same value from higher-rank origin -> confirmed, origin upgrades to "ioc" (never "both")
    f2 = ir.put(ir.clocks, "hse_hz", 8_000_000, origin="ioc", locator="ioc:HSE")
    assert f2.status == "confirmed" and f2.origin == "ioc" and set(f2.origins) == {"ioc", "uvprojx"}
    assert len(ir.conflicts) == 0

    # Conflicting value from highest-rank "source" -> source wins & conflict recorded
    f3 = ir.put(ir.clocks, "hse_hz", 25_000_000, origin="source", locator="stm32.h:10")
    assert f3.status == "conflict" and f3.origin == "source" and f3.value == 25_000_000
    assert len(ir.conflicts) == 1


def test_uvprojx_parser_cpu_dash_range_and_ocm(tmp_path: Path) -> None:
    uv = tmp_path / "dash.uvprojx"
    uv.write_text(
        _make_uvprojx(
            cpu='IRAM1(0x20000000-0x20004FFF) IROM1(0x08000000-0x0800FFFF) CLOCK(12000000) CPUTYPE("Cortex-M3")',
            ocm_irom=("0x08000000", "0x10000"),
            ocm_iram=("0x20000000", "0x5000"),
            c99=0,
            ac6=1,
            microlib=0,
            misc_controls="--gnu",
        ),
        encoding="utf-8",
    )
    parsed = parse_uvprojx_file(uv)
    t = parsed["targets"][0]
    assert t["cpu"]["clock_hz"] == 12_000_000
    assert t["cpu"]["cpu_type"] == "Cortex-M3"
    assert t["cpu"]["irom"][0]["size"] == 0x10000
    assert t["cpu"]["iram"][0]["size"] == 0x5000
    assert t["on_chip_memories"]["irom"][0]["size"] == 0x10000
    assert t["c99"] is False and t["ac6"] is True and t["microlib"] is False
    assert t["misc_controls"] == "--gnu"


def test_strip_c_comments_preserves_line_numbers() -> None:
    code = "int a = 1;\n/* multi\nline\nfor (int i=0;i<10;i++) */\nprintf(\"// not comment\");\nint b = 2;\n"
    stripped = strip_c_comments_and_strings(code)
    assert len(stripped.splitlines()) == len(code.splitlines())
    assert "for (int" not in stripped
    assert "// not comment" not in stripped


# ---------------------------------------------------------------------------
# 3. All 9 UV_* rules (positive + negative / zero-false-positive boundary tests)
# ---------------------------------------------------------------------------

def test_uv_rule_1_device_memory_mismatch_and_bootloader_ok(tmp_path: Path) -> None:
    # Over-capacity Flash (128 KB configured on 64 KB STM32F103C8) -> CRITICAL
    p_bad = tmp_path / "over_mem"
    uv_bad = _scaffold_basic_keil(
        p_bad,
        device="STM32F103C8",
        ocm_irom=("0x08000000", "0x20000"),  # 128 KB > 64 KB
        ocm_iram=("0x20000000", "0x10000"),  # 64 KB > 20 KB
    )
    rep = audit_project(uvprojx_path=uv_bad)
    mem_hits = [f for f in rep["findings"] if f["code"] == "UV_DEVICE_MEMORY_MISMATCH"]
    assert len(mem_hits) == 2 and all(f["severity"] == "CRITICAL" for f in mem_hits)

    # Bootloader shrunk partition (48 KB Flash @ 0x08004000, 16 KB RAM) -> 0 false positives!
    p_boot = tmp_path / "boot_ok"
    uv_boot = _scaffold_basic_keil(
        p_boot,
        device="STM32F103C8",
        ocm_irom=("0x08004000", "0xC000"),  # 48 KB ends at 0x08010000 <= 64 KB
        ocm_iram=("0x20000000", "0x4000"),  # 16 KB <= 20 KB
    )
    rep_boot = audit_project(uvprojx_path=uv_boot)
    assert not any(f["code"] == "UV_DEVICE_MEMORY_MISMATCH" for f in rep_boot["findings"])


def test_uv_rule_2_xtal_clock_inconsistent_and_cl_branch(tmp_path: Path) -> None:
    # 12 MHz <Cpu>CLOCK vs 8 MHz stm32f10x.h (#else branch for STM32F10X_MD) -> WARN
    p1 = tmp_path / "xtal_bad"
    uv1 = _scaffold_basic_keil(
        p1,
        cpu='IRAM(0x20000000,0x5000) IROM(0x08000000,0x10000) CPUTYPE("Cortex-M3") CLOCK(12000000)',
    )
    rep1 = audit_project(uvprojx_path=uv1)
    assert any(f["code"] == "UV_XTAL_CLOCK_INCONSISTENT" and f["severity"] == "WARN" for f in rep1["findings"])
    # Check uv-only skipped IOC rules are aggregated transparently
    assert any(s["reason"] == "SKIPPED_NEEDS_IOC" for s in rep1["skipped"])

    # Matching 8 MHz -> silent
    p2 = tmp_path / "xtal_ok"
    uv2 = _scaffold_basic_keil(p2)
    rep2 = audit_project(uvprojx_path=uv2)
    assert not any(f["code"] == "UV_XTAL_CLOCK_INCONSISTENT" for f in rep2["findings"])


def test_uv_rule_3_startup_mismatch(tmp_path: Path) -> None:
    p = tmp_path / "startup_bad"
    uv = _scaffold_basic_keil(
        p,
        device="STM32F103C8",  # MD (64KB)
        defines="USE_STDPERIPH_DRIVER,STM32F10X_HD",
        files=[("User", r".\User\main.c"), ("Start", r".\Start\startup_stm32f10x_hd.s")],
    )
    (p / "Start" / "startup_stm32f10x_hd.s").write_text("; hd\n", encoding="utf-8")
    rep = audit_project(uvprojx_path=uv)
    assert any(f["code"] == "UV_STARTUP_MISMATCH" and f["severity"] == "CRITICAL" for f in rep["findings"])


def test_uv_rule_4_c99_required_and_comment_immunity(tmp_path: Path) -> None:
    # uC99=0 + real for(int i=0;...) -> HIGH
    p1 = tmp_path / "c99_bad"
    uv1 = _scaffold_basic_keil(p1, c99=0, ac6=0)
    (p1 / "User" / "main.c").write_text("int main(void){ for (int i = 0; i < 5; i++) {} return 0; }\n", encoding="utf-8")
    assert any(f["code"] == "UV_C99_REQUIRED" for f in audit_project(uvprojx_path=uv1)["findings"])

    # Commented-out for(int i=0;...) -> 0 false positives!
    p2 = tmp_path / "c99_comment"
    uv2 = _scaffold_basic_keil(p2, c99=0, ac6=0)
    (p2 / "User" / "main.c").write_text("int main(void){ /* for (int i = 0; i < 5; i++) */ return 0; }\n", encoding="utf-8")
    assert not any(f["code"] == "UV_C99_REQUIRED" for f in audit_project(uvprojx_path=uv2)["findings"])

    # MiscControls --c99 -> 0 false positives!
    p3 = tmp_path / "c99_flag"
    uv3 = _scaffold_basic_keil(p3, c99=0, ac6=0, misc_controls="--c99")
    (p3 / "User" / "main.c").write_text("int main(void){ for (int i = 0; i < 5; i++) {} return 0; }\n", encoding="utf-8")
    assert not any(f["code"] == "UV_C99_REQUIRED" for f in audit_project(uvprojx_path=uv3)["findings"])


def test_uv_rule_5_ac6_migration_risk(tmp_path: Path) -> None:
    p = tmp_path / "ac6"
    uv = _scaffold_basic_keil(p, ac6=1)
    (p / "User" / "main.c").write_text("__asm void jump(void) {}\nint buf __at(0x20001000);\n", encoding="utf-8")
    assert any(f["code"] == "UV_AC6_MIGRATION_RISK" for f in audit_project(uvprojx_path=uv)["findings"])


def test_uv_rule_6_microlib_printf_and_no_semihosting_ok(tmp_path: Path) -> None:
    p1 = tmp_path / "semi_bad"
    uv1 = _scaffold_basic_keil(p1, microlib=0)
    (p1 / "User" / "main.c").write_text('#include <stdio.h>\nint main(void){ printf("hi"); return 0; }\n', encoding="utf-8")
    assert any(f["code"] == "UV_MICROLIB_PRINTF" for f in audit_project(uvprojx_path=uv1)["findings"])

    # With __use_no_semihosting -> 0 false positives!
    p2 = tmp_path / "semi_ok"
    uv2 = _scaffold_basic_keil(p2, microlib=0)
    (p2 / "User" / "main.c").write_text(
        '#pragma import(__use_no_semihosting)\nvoid _sys_exit(int x){}\nint main(void){ printf("hi"); }\n',
        encoding="utf-8",
    )
    assert not any(f["code"] == "UV_MICROLIB_PRINTF" for f in audit_project(uvprojx_path=uv2)["findings"])


def test_uv_rule_7_8_9_broken_ref_untracked_source_define_conflict(tmp_path: Path) -> None:
    p = tmp_path / "misc_uv"
    uv = _scaffold_basic_keil(
        p,
        defines="USE_STDPERIPH_DRIVER,USE_HAL_DRIVER,STM32F10X_MD,STM32F10X_HD",
        includes=r".\Start;.\User;.\Hardware;.\MissingInc",
        files=[
            ("User", r".\User\main.c"),
            ("User", r".\User\ghost.c"),
            ("Hardware", r".\Hardware\PWM.c"),
            ("Start", r".\Start\startup_stm32f10x_md.s"),
        ],
    )
    (p / "Hardware" / "PWM.c").write_text("void PWM_Init(void) {}\n", encoding="utf-8")
    # Untracked OLED.c + OLED.h in compiled Hardware/ dir -> UV_SOURCE_NOT_COMPILED
    (p / "Hardware" / "OLED.h").write_text("void OLED_Init(void);\n", encoding="utf-8")
    (p / "Hardware" / "OLED.c").write_text("void OLED_Init(void) {}\n", encoding="utf-8")
    # Stray scratch.c with NO header and NOT included -> must NOT trigger false positive
    (p / "Hardware" / "scratch.c").write_text("static void helper(void) {}\n", encoding="utf-8")

    rep = audit_project(uvprojx_path=uv)
    codes = {f["code"] for f in rep["findings"]}
    assert "UV_BROKEN_FILE_REF" in codes
    assert "UV_DEFINE_CONFLICT" in codes
    untracked = [f for f in rep["findings"] if f["code"] == "UV_SOURCE_NOT_COMPILED"]
    assert len(untracked) == 1 and "OLED.c" in untracked[0]["title"]


# ---------------------------------------------------------------------------
# 4. Cross-source rules (BUG-06 HSE_VALUE_MISMATCH, BUG-07 X_PIN_DRIVEN_BY_PERIPH_AND_GPIO, X_IOC_PERIPH_NOT_COMPILED)
# ---------------------------------------------------------------------------

def test_cross_hse_mismatch_pin_dual_drive_and_missing_driver(tmp_path: Path) -> None:
    p = tmp_path / "dual_proj"
    uv = _scaffold_basic_keil(
        p,
        files=[
            ("User", r".\User\main.c"),
            ("Hardware", r".\Hardware\PWM.c"),
            ("Library", r".\Library\stm32f10x_gpio.c"),
            ("Start", r".\Start\startup_stm32f10x_md.s"),
        ],
    )
    (p / "Library").mkdir(exist_ok=True)
    (p / "Library" / "stm32f10x_gpio.c").write_text("/* spl gpio */\n", encoding="utf-8")
    (p / "Hardware" / "PWM.c").write_text(
        "#define LED_PORT GPIOB\n"
        "#define LED_PIN GPIO_Pin_6\n"
        "void PWM_Init(void) {\n"
        "  GPIO_InitTypeDef s;\n"
        "  s.GPIO_Mode = GPIO_Mode_AF_PP;\n"
        "  s.GPIO_Pin = GPIO_Pin_8 | GPIO_Pin_9;\n"
        "  GPIO_Init(GPIOB, &s);\n"
        "  TIM_OC3Init(TIM4, 0);\n"
        "  GPIO_WriteBit(LED_PORT, LED_PIN, 1);\n"
        "}\n",
        encoding="utf-8",
    )
    ioc = p / "dual.ioc"
    ioc.write_text(
        "Mcu.UserName=STM32F103C8Tx\n"
        "RCC.HSE_VALUE=25000000\n"
        "RCC.SYSCLKFreq_VALUE=72000000\n"
        "RCC.PCLK1Freq_VALUE=36000000\n"
        "RCC.PCLK2Freq_VALUE=72000000\n"
        "PB6.Signal=TIM4_CH1\n"
        "PB8.Signal=GPIO_Output\n"
        "PB9.Signal=GPIO_Output\n"
        "TIM4.Period=99\n",
        encoding="utf-8",
    )
    rep = audit_project(ioc, uv)
    codes = {f["code"] for f in rep["findings"]}
    # BUG-06: .ioc 25 MHz vs Start/stm32f10x.h 8 MHz
    assert "HSE_VALUE_MISMATCH" in codes
    # BUG-07: PB6 (Path A: .ioc TIM4_CH1 + 1-layer macro GPIO_WriteBit) AND PB8/PB9 (Path B: .ioc GPIO_Output + AF_PP)
    pin_hits = [f for f in rep["findings"] if f["code"] == "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO"]
    hit_text = " ".join(f["title"] for f in pin_hits)
    assert "PB6" in hit_text and "PB8" in hit_text and "PB9" in hit_text
    # Missing stm32f10x_tim.c driver for TIM4
    assert "X_IOC_PERIPH_NOT_COMPILED" in codes
    # Uniform severity contract
    assert all(f["severity"] in {"CRITICAL", "HIGH", "WARN", "INFO"} for f in rep["findings"])


# ---------------------------------------------------------------------------
# 5. Multi-target selection + MCP & CLI uv-only / ambiguous E2E
# ---------------------------------------------------------------------------

def test_multi_target_and_mcp_cli_uv_only_e2e(tmp_path: Path, capsys) -> None:
    p = tmp_path / "mt"
    extra_t = """
    <Target>
      <TargetName>Bootloader</TargetName>
      <TargetOption>
        <TargetCommonOption>
          <Device>STM32F103C8</Device>
          <Cpu>IRAM(0x20000000,0x5000) IROM(0x08000000,0x4000) CLOCK(8000000)</Cpu>
        </TargetCommonOption>
        <TargetArmAds><Cads><uC99>1</uC99><VariousControls><Define>STM32F10X_MD</Define></VariousControls></Cads></TargetArmAds>
      </TargetOption>
      <Groups/>
    </Target>"""
    uv = _scaffold_basic_keil(
        p,
        target_name="App",
        cpu='IRAM(0x20000000,0x5000) IROM(0x08000000,0x10000) CLOCK(12000000)',
        extra_target_xml=extra_t,
    )
    rep_boot = audit_project(uvprojx_path=uv, target_name="Bootloader")
    assert rep_boot["sources"]["targets"] == ["Bootloader"]
    assert not any(f["code"] == "UV_XTAL_CLOCK_INCONSISTENT" for f in rep_boot["findings"])

    with pytest.raises(ValueError, match="Available targets"):
        audit_project(uvprojx_path=uv, target_name="NonExistent")

    # MCP server uv-only & directory discovery + AmbiguousProjectError handling
    reg = WorkspaceRegistry(data_dir=tmp_path / "data", workspace_dir=tmp_path, demo_dir=tmp_path / "no_demo")
    srv = McpDocsServer(registry=reg, default_lang="zh")
    try:
        res = srv._call_tool("audit_project", {"path": str(p)})
        assert res.get("isError") is not True
        assert res["structuredContent"]["mode"] == "uv_only"

        # Ambiguous directory returns isError=False with structured candidates
        amb_dir = tmp_path / "amb"
        (amb_dir / "a").mkdir(parents=True)
        (amb_dir / "b").mkdir(parents=True)
        (amb_dir / "a" / "p1.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
        (amb_dir / "b" / "p2.uvprojx").write_text(_make_uvprojx(), encoding="utf-8")
        amb_res = srv._call_tool("audit_project", {"path": str(amb_dir)})
        assert amb_res.get("isError") is False
        assert amb_res["structuredContent"]["error"] == "AMBIGUOUS_PROJECT"
        assert len(amb_res["structuredContent"]["candidates"]) == 2
    finally:
        reg.close()

    # CLI uv-only E2E
    rc = cli_main(["--data-dir", str(tmp_path / "cli_data"), "audit", str(uv), "--json"])
    assert rc == 0
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["mode"] == "uv_only"
    assert any(f["code"] == "UV_XTAL_CLOCK_INCONSISTENT" for f in out_json["findings"])


# ---------------------------------------------------------------------------
# 6. Brutal fuzz regressions solidified in v0.7.8 (ReDoS, struct reuse, empty path)
# ---------------------------------------------------------------------------

def test_v078_fuzz_regressions_redos_struct_reuse_and_empty_path(tmp_path: Path) -> None:
    import time

    # 1. O(N) guarantee on unterminated escaped quotes (was O(N^2) ReDoS before fix)
    evil = 'const char *s = "' + '\\"' * 50_000
    t0 = time.perf_counter()
    stripped = strip_c_comments_and_strings(evil)
    assert (time.perf_counter() - t0) < 0.5
    assert stripped.count("\n") == evil.count("\n")

    # 2. Empty / whitespace path must raise ValueError, never silently scan CWD
    for kwargs in ({"path": ""}, {"path": "   "}, {"ioc_path": ""}, {"uvprojx_path": ""}):
        with pytest.raises(ValueError):
            discover_project(**kwargs)

    # 3. Reused GPIO_InitTypeDef struct: AF_PP on PB6 followed by Out_PP on PB12 must NOT false-flag PB12
    p = tmp_path / "reuse"
    uv = _scaffold_basic_keil(p)
    (p / "User" / "main.c").write_text(
        "void init(void) {\n"
        "  GPIO_InitTypeDef s;\n"
        "  s.GPIO_Mode = GPIO_Mode_AF_PP;\n"
        "  s.GPIO_Pin = GPIO_Pin_6;\n"
        "  GPIO_Init(GPIOB, &s);\n"
        "  s.GPIO_Mode = GPIO_Mode_Out_PP;\n"
        "  s.GPIO_Pin = GPIO_Pin_12;\n"
        "  GPIO_Init(GPIOB, &s);\n"
        "  GPIO_WriteBit(GPIOB, GPIO_Pin_12, 1);\n"
        "}\n",
        encoding="utf-8",
    )
    ioc = p / "reuse.ioc"
    ioc.write_text(
        "Mcu.UserName=STM32F103C8Tx\n"
        "RCC.HSE_VALUE=8000000\n"
        "RCC.SYSCLKFreq_VALUE=72000000\n"
        "PB6.Signal=TIM4_CH1\n"
        "PB12.Signal=GPIO_Output\n",
        encoding="utf-8",
    )
    rep = audit_project(ioc, uv)
    assert not any(f["code"] == "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO" for f in rep["findings"])

