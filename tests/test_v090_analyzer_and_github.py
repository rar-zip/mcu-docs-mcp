"""v0.9.0 panoramic project analyzer, 8 deterministic optimizer rules & privacy-safe GitHub search kit tests."""

from __future__ import annotations

import json
from pathlib import Path
import urllib.error

import pytest

from mcu_docs_mcp.cli import main as cli_main
from mcu_docs_mcp.github_reference import (
    build_github_search_kit,
    sanitize_mcu_family,
    search_similar_github_projects,
)
from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.pin_af import PinDatabase
from mcu_docs_mcp.project_analyzer import analyze_project
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


def _make_project(
    root: Path,
    *,
    device: str = "STM32F407VG",
    cpu: str = 'IRAM(0x20000000,0x30000) IROM(0x08000000,0x100000) CPUTYPE("Cortex-M4") CLOCK(8000000)',
    optim: int = 1,
    fpu_mode: int = 0,
    defines: str = "USE_HAL_DRIVER,STM32F407xx",
    files: list[tuple[str, str]] | None = None,
    output_name: str = "fw_app",
    ioc_text: str | None = None,
    map_text: str | None = None,
) -> tuple[Path | None, Path]:
    (root / "User").mkdir(parents=True, exist_ok=True)
    (root / "Hardware").mkdir(parents=True, exist_ok=True)
    (root / "Listings").mkdir(parents=True, exist_ok=True)
    fps = files if files is not None else [("User", r".\User\main.c")]
    groups: dict[str, list[str]] = {}
    for g, fp in fps:
        groups.setdefault(g, []).append(fp)
    g_xml = "".join(
        f"<Group><GroupName>{g}</GroupName><Files>"
        + "".join(f"<File><FileName>{Path(fp).name}</FileName><FilePath>{fp}</FilePath></File>" for fp in gfps)
        + "</Files></Group>"
        for g, gfps in groups.items()
    )
    uv = root / "Project.uvprojx"
    uv.write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
<Project><Targets><Target>
  <TargetName>App</TargetName>
  <TargetOption>
    <TargetCommonOption>
      <Device>{device}</Device><OutputName>{output_name}</OutputName><Cpu>{cpu}</Cpu><uAC6>0</uAC6>
    </TargetCommonOption>
    <TargetArmAds>
      <ArmAdsMisc><useUlib>1</useUlib><nArmFpu>{fpu_mode}</nArmFpu></ArmAdsMisc>
      <Cads><Optim>{optim}</Optim><uC99>1</uC99><VariousControls>
        <Define>{defines}</Define><IncludePath>.\\User;.\\Hardware</IncludePath>
      </VariousControls></Cads>
    </TargetArmAds>
  </TargetOption>
  <Groups>{g_xml}</Groups>
</Target></Targets></Project>""",
        encoding="utf-8",
    )
    ioc_path = None
    if ioc_text is not None:
        ioc_path = root / "app.ioc"
        ioc_path.write_text(ioc_text, encoding="utf-8")
    if map_text is not None:
        (root / "Listings" / f"{output_name}.map").write_text(map_text, encoding="utf-8")
    return ioc_path, uv


# ---------------------------------------------------------------------------
# 1. All 8 deterministic optimization rules + ArmLink .map parsing
# ---------------------------------------------------------------------------

def test_optimizer_all_8_rules_with_evidence(tmp_path: Path) -> None:
    proj = tmp_path / "opt_full"
    (proj / "User").mkdir(parents=True)
    (proj / "Hardware").mkdir(parents=True)

    # main.c triggers: OPT_FPU_UNUSED (float/sinf), OPT_ISR_BLOCKING_CALL (HAL_Delay inside IRQ),
    # OPT_PERIPH_NO_DMA (HAL_UART_Transmit without DMA), and X_PIN conflict on PB6
    (proj / "User" / "main.c").write_text(
        '#include "PWM.h"\n'
        '#include "OLED.h"\n'
        "void TIM2_IRQHandler(void) {\n"
        "  HAL_Delay(10);\n"
        "}\n"
        "float compute_pid(float err) { return sinf(err) * 1.5f; }\n"
        "int main(void) {\n"
        "  uint8_t buf[4] = {0};\n"
        "  HAL_UART_Transmit(0, buf, 4, 100);\n"
        "  HAL_GPIO_WritePin(GPIOB, GPIO_PIN_6, 1);\n"
        "  return 0;\n"
        "}\n",
        encoding="utf-8",
    )
    (proj / "Hardware" / "PWM.h").write_text("void PWM_Init(void);\n", encoding="utf-8")
    (proj / "Hardware" / "PWM.c").write_text('#include "PWM.h"\nvoid PWM_Init(void){}\n', encoding="utf-8")
    # Untracked OLED.c -> triggers OPT_DEAD_OR_UNTRACKED_CODE & UV_SOURCE_NOT_COMPILED
    (proj / "Hardware" / "OLED.h").write_text("void OLED_Init(void);\n", encoding="utf-8")
    (proj / "Hardware" / "OLED.c").write_text("void OLED_Init(void){}\n", encoding="utf-8")

    ioc_text = (
        "Mcu.UserName=STM32F407VGTx\n"
        "RCC.HSE_VALUE=8000000\n"
        "RCC.SYSCLKFreq_VALUE=32000000\n"  # 32 MHz <= 50% of 168 MHz -> OPT_CLOCK_UNDERUTILIZED
        "RCC.PCLK1Freq_VALUE=16000000\n"
        "RCC.PCLK2Freq_VALUE=32000000\n"
        "PB6.Signal=TIM4_CH1\n"
        "USART1.BaudRate=115200\n"
    )
    # 90% Flash (943718 / 1048576) & 85% RAM (167116 / 196608) -> OPT_MAP_MEMORY_PRESSURE
    map_text = (
        "==============================================================================\n"
        "    Total RO  Size (Code + RO Data)               940000 ( 917.97kB)\n"
        "    Total RW  Size (RW Data + ZI Data)            167116 ( 163.20kB)\n"
        "    Total ROM Size (Code + RO Data + RW Data)     943718 ( 921.60kB)\n"
        "==============================================================================\n"
    )
    ioc, uv = _make_project(
        proj,
        device="STM32F407VG",
        optim=1,  # -O0 -> OPT_COMPILER_LEVEL_O0
        fpu_mode=0,  # disabled -> OPT_FPU_UNUSED
        files=[("User", r".\User\main.c"), ("Hardware", r".\Hardware\PWM.c")],
        ioc_text=ioc_text,
        map_text=map_text,
    )

    # Pin DB with alternative TIM4_CH1 pin PD12 -> OPT_PIN_CONFLICT_ALTERNATIVE
    pin_xml = tmp_path / "f407_pins.xml"
    pin_xml.write_text(
        '<Mcu RefName="STM32F407VGTx">'
        '<Pin Name="PB6" Position="92" Type="I/O"><Signal Name="TIM4_CH1"/></Pin>'
        '<Pin Name="PD12" Position="59" Type="I/O"><Signal Name="TIM4_CH1"/></Pin>'
        "</Mcu>",
        encoding="utf-8",
    )
    pin_db = PinDatabase.from_xml(pin_xml)

    res = analyze_project(ioc, uv, goal="调试 OLED 不亮与 TIM4 PWM", pin_db=pin_db, lang="zh")

    opt_ids = {o["id"] for o in res["optimizations"]}
    assert opt_ids == {
        "OPT_COMPILER_LEVEL_O0",
        "OPT_FPU_UNUSED",
        "OPT_ISR_BLOCKING_CALL",
        "OPT_PERIPH_NO_DMA",
        "OPT_CLOCK_UNDERUTILIZED",
        "OPT_MAP_MEMORY_PRESSURE",
        "OPT_PIN_CONFLICT_ALTERNATIVE",
        "OPT_DEAD_OR_UNTRACKED_CODE",
    }

    # Verify .map metrics & pin alternative recommendation
    mem = res["architecture"]["hardware_profile"]["memory_usage"]
    assert mem["map_available"] is True
    assert mem["flash_used_bytes"] == 943718
    assert mem["flash_pct"] == 90.0
    pin_opt = next(o for o in res["optimizations"] if o["id"] == "OPT_PIN_CONFLICT_ALTERNATIVE")
    assert "PD12" in pin_opt["evidence"]

    # Verify architecture layers, edges, Mermaid flowchart & readiness
    sw = res["architecture"]["software_architecture"]
    assert "flowchart LR" in sw["mermaid"]
    assert "OLED.c [NOT COMPILED]" in sw["mermaid"]
    assert any(e["from"].endswith("main.c") and e["to"].endswith("PWM.c") for e in sw["edges"])
    assert res["errors_and_readiness"]["test_readiness"] == "HIGH_HW_RISK"

    # Goal focus surfaces OLED & TIM4/PWM related items
    gf = res["errors_and_readiness"]["goal_focus"]
    assert gf is not None
    assert len(gf["matched_findings"]) >= 1
    assert any("OLED" in m or "PWM" in m for m in gf["matched_modules"])


def test_readiness_states_blocked_and_ready(tmp_path: Path) -> None:
    # Missing file -> BLOCKED_BUILD
    p1 = tmp_path / "blocked"
    _ioc, uv1 = _make_project(p1, optim=3, files=[("User", r".\User\missing.c")])
    r1 = analyze_project(uvprojx_path=uv1)
    assert r1["errors_and_readiness"]["test_readiness"] == "BLOCKED_BUILD"

    # Clean project (optim=-O2, matching clock, no warnings) -> READY_FOR_TEST
    p2 = tmp_path / "ready"
    (p2 / "User").mkdir(parents=True)
    (p2 / "User" / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
    ioc2, uv2 = _make_project(
        p2,
        device="STM32F103C8",
        cpu='IRAM(0x20000000,0x5000) IROM(0x08000000,0x10000) CPUTYPE("Cortex-M3") CLOCK(8000000)',
        optim=3,
        defines="USE_STDPERIPH_DRIVER,STM32F10X_MD",
        ioc_text="Mcu.UserName=STM32F103C8Tx\nRCC.HSE_VALUE=8000000\nRCC.SYSCLKFreq_VALUE=72000000\n",
    )
    r2 = analyze_project(ioc2, uv2)
    assert r2["errors_and_readiness"]["test_readiness"] == "READY_FOR_TEST"
    assert r2["optimizations"] == []


# ---------------------------------------------------------------------------
# 2. PRIVACY SANITIZATION REDLINE TEST (ZERO local paths / private names in GitHub queries)
# ---------------------------------------------------------------------------

def test_privacy_redline_zero_leakage_in_github_search_kit(tmp_path: Path) -> None:
    secret_dir = tmp_path / "SecretCorp_ZhangSan_TeamAlpha_2026"
    (secret_dir / "User").mkdir(parents=True)
    (secret_dir / "Hardware").mkdir(parents=True)
    (secret_dir / "User" / "proprietary_radar_secret_algo.c").write_text(
        "// Author: ZhangSan phone 13800138000 api_key=sk-top-secret-999\n"
        '#include "OLED.h"\n'
        "void TIM4_Setup(void) { TIM_OC1Init(TIM4, 0); }\n",
        encoding="utf-8",
    )
    (secret_dir / "Hardware" / "OLED.h").write_text("void OLED_Init(void);\n", encoding="utf-8")

    ioc, uv = _make_project(
        secret_dir,
        device="STM32F103C8",
        defines="USE_STDPERIPH_DRIVER,STM32F10X_MD",
        files=[("User", r".\User\proprietary_radar_secret_algo.c")],
        ioc_text=(
            "Mcu.UserName=STM32F103C8Tx\n"
            "ProjectManager.ProjectName=TopSecret_UAV_Controller_ZhangSan\n"
            "RCC.HSE_VALUE=8000000\n"
            "RCC.SYSCLKFreq_VALUE=72000000\n"
        ),
    )
    res = analyze_project(ioc, uv)
    kit_blob = json.dumps(res["github_search_kit"], ensure_ascii=False).lower()

    # NONE of these sensitive tokens may EVER leak into the search kit!
    for forbidden in (
        "secretcorp",
        "zhangsan",
        "teamalpha",
        "proprietary",
        "radar",
        "topsecret",
        "uav",
        "13800138000",
        "sk-top-secret",
        str(tmp_path).lower(),
    ):
        assert forbidden not in kit_blob, f"PRIVACY LEAK DETECTED: {forbidden!r} appeared in github_search_kit!"

    # ONLY public curated hardware tokens appear
    fp = res["github_search_kit"]["fingerprint"]
    assert fp["mcu_family"] == "STM32F103"
    assert "OLED" in fp["modules"]
    assert "TIM_PWM" in fp["peripherals"]
    assert len(res["github_search_kit"]["queries"]) >= 2


# ---------------------------------------------------------------------------
# 3. search_similar_github_projects: ranking, 24h cache & 403/offline degradation
# ---------------------------------------------------------------------------

def test_search_similar_github_projects_ranking_cache_and_403_degrade(tmp_path: Path) -> None:
    calls: list[str] = []
    mock_payload = json.dumps(
        {
            "items": [
                {
                    "full_name": "alice/stm32f103-oled-pwm-car",
                    "html_url": "https://github.com/alice/stm32f103-oled-pwm-car",
                    "stargazers_count": 120,
                    "pushed_at": "2025-11-01T00:00:00Z",
                    "language": "C",
                    "description": "STM32F103 HAL OLED TIM PWM smart car",
                    "topics": ["stm32f103", "oled", "pwm"],
                },
                {
                    "full_name": "bob/unrelated-docs",
                    "html_url": "https://github.com/bob/unrelated-docs",
                    "stargazers_count": 300,
                    "pushed_at": "2019-01-01T00:00:00Z",
                    "language": "Markdown",
                    "description": "Old markdown notes",
                    "topics": [],
                },
            ]
        }
    ).encode("utf-8")

    def fake_ok(url: str) -> bytes:
        calls.append(url)
        return mock_payload

    cache_dir = tmp_path / "gh_cache"
    r1 = search_similar_github_projects(
        mcu="STM32F103C8Tx",
        peripherals=["TIM_PWM", "I2C"],
        modules=["OLED"],
        cache_dir=cache_dir,
        http_get=fake_ok,
    )
    assert r1["degraded"] is False and r1["cached"] is False
    assert len(calls) == 1
    assert r1["repositories"][0]["full_name"] == "alice/stm32f103-oled-pwm-car"

    # Second identical call hits 24h cache with 0 network calls!
    r2 = search_similar_github_projects(
        mcu="STM32F103C8Tx",
        peripherals=["TIM_PWM", "I2C"],
        modules=["OLED"],
        cache_dir=cache_dir,
        http_get=fake_ok,
    )
    assert r2["cached"] is True and len(calls) == 1

    # 403 rate limit gracefully degrades without raising and preserves github_search_kit
    def fake_403(url: str) -> bytes:
        raise urllib.error.HTTPError(url, 403, "rate limit exceeded", hdrs={}, fp=None)

    r3 = search_similar_github_projects(mcu="STM32G474RETx", modules=["FOC"], http_get=fake_403)
    assert r3["degraded"] is True
    assert r3["repositories"] == []
    assert "403" in r3["degrade_reason"]
    assert r3["github_search_kit"]["fingerprint"]["mcu_family"] == "STM32G474"

    # Offline network error gracefully degrades too
    def fake_offline(url: str) -> bytes:
        raise OSError("network unreachable")

    r4 = search_similar_github_projects(mcu="STM32H743", http_get=fake_offline)
    assert r4["degraded"] is True and r4["repositories"] == []

    # Null items list in API response must never crash
    r5 = search_similar_github_projects(mcu="STM32F103", http_get=lambda _u: b'{"items": null}')
    assert r5["degraded"] is False and r5["repositories"] == []

    # Sanitizer strips non-MCU junk
    assert sanitize_mcu_family("MyPrivateBoard_123") == ""
    assert sanitize_mcu_family("STM32G474RETx") == "STM32G474"


# ---------------------------------------------------------------------------
# 4. MCP & CLI E2E for analyze_project and search_similar_github_projects
# ---------------------------------------------------------------------------

def test_v090_mcp_and_cli_e2e(tmp_path: Path, capsys) -> None:
    proj = tmp_path / "e2e_proj"
    (proj / "User").mkdir(parents=True)
    (proj / "User" / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
    _ioc, uv = _make_project(proj, device="STM32F103C8", defines="USE_STDPERIPH_DRIVER,STM32F10X_MD")

    reg = WorkspaceRegistry(data_dir=tmp_path / "mcp_data", workspace_dir=tmp_path, demo_dir=tmp_path / "no_demo")
    srv = McpDocsServer(registry=reg, default_lang="zh")
    try:
        r_an = srv._call_tool("analyze_project", {"path": str(proj), "goal": "检查优化等级"})
        assert r_an.get("isError") is not True
        sc = r_an["structuredContent"]
        assert sc["architecture"]["hardware_profile"]["mcu"] == "STM32F103C8"
        assert "github_search_kit" in sc

        # Ambiguous directory in analyze_project returns isError=False + candidates
        amb = tmp_path / "amb_an"
        (amb / "a").mkdir(parents=True)
        (amb / "b").mkdir(parents=True)
        (amb / "a" / "p.uvprojx").write_text("<Project><Targets/></Project>", encoding="utf-8")
        (amb / "b" / "p.uvprojx").write_text("<Project><Targets/></Project>", encoding="utf-8")
        r_amb = srv._call_tool("analyze_project", {"path": str(amb)})
        assert r_amb["isError"] is False
        assert r_amb["structuredContent"]["error"] == "AMBIGUOUS_PROJECT"
    finally:
        reg.close()

    # CLI `mcu-docs analyze` E2E
    rc = cli_main(["--data-dir", str(tmp_path / "cli_d"), "analyze", str(uv), "--goal", "优化", "--json"])
    assert rc == 0
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["mode"] == "uv_only"
    assert any(o["id"] == "OPT_COMPILER_LEVEL_O0" for o in out_json["optimizations"])
