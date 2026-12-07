"""v0.9.1 regression tests: NEW-09 Keil .map path discovery, viewer zoom-fab & external link bridges."""

from __future__ import annotations

import os
from pathlib import Path
import time

import pytest

from mcu_docs_mcp.manual_catalog import MANUAL_CATALOG, VENDOR_PORTALS
from mcu_docs_mcp.project_analyzer import analyze_project
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file
from mcu_docs_mcp.web_viewer import _build_host_shell_html

_SAMPLE_MAP = """ARM Linker, 5.06 update 7 (build 960)
==============================================================================
    Total RO  Size (Code + RO Data)                24576 (  24.00kB)
    Total RW  Size (RW Data + ZI Data)              4096 (   4.00kB)
    Total ROM Size (Code + RO Data + RW Data)      25088 (  24.50kB)
==============================================================================
"""


def _write_minimal_uvprojx(
    proj_path: Path,
    *,
    output_dir: str = ".\\Objects\\",
    listing_path: str = "",
    output_name: str = "demo_fw",
    device: str = "STM32F103C8",
) -> None:
    proj_path.parent.mkdir(parents=True, exist_ok=True)
    xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<Project xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <Targets>
    <Target>
      <TargetName>Target 1</TargetName>
      <TargetOption>
        <TargetCommonOption>
          <Device>{device}</Device>
          <Vendor>STMicroelectronics</Vendor>
          <OutputDirectory>{output_dir}</OutputDirectory>
          <OutputName>{output_name}</OutputName>
          <ListingPath>{listing_path}</ListingPath>
          <uAC6>0</uAC6>
          <Cpu>IROM(0x08000000,0x10000) IRAM(0x20000000,0x5000) CPUTYPE("Cortex-M3") CLOCK(12000000)</Cpu>
        </TargetCommonOption>
        <TargetArmAds>
          <ArmAdsMisc><useUlib>1</useUlib></ArmAdsMisc>
          <Cads>
            <Optim>4</Optim>
            <uC99>1</uC99>
            <VariousControls>
              <Define>STM32F10X_MD,USE_STDPERIPH_DRIVER</Define>
              <IncludePath>.</IncludePath>
            </VariousControls>
          </Cads>
        </TargetArmAds>
      </TargetOption>
      <Groups>
        <Group>
          <GroupName>User</GroupName>
          <Files>
            <File>
              <FileName>main.c</FileName>
              <FileType>1</FileType>
              <FilePath>.\\main.c</FilePath>
            </File>
          </Files>
        </Group>
      </Groups>
    </Target>
  </Targets>
</Project>
"""
    proj_path.write_text(xml, encoding="utf-8")
    (proj_path.parent / "main.c").write_text("int main(void) { while (1) {} }\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("output_dir", "listing_path", "map_rel_from_proj"),
    [
        (".\\Objects\\", "", "Objects/demo_fw.map"),
        (".\\Output\\", "", "Output/demo_fw.map"),
        (".\\MDK-ARM\\", "", "MDK-ARM/demo_fw.map"),
        (".\\MDK-ARM\\Objects\\", "", "MDK-ARM/Objects/demo_fw.map"),
        (".\\build\\", "", "build/demo_fw.map"),
        (".\\", "", "demo_fw.map"),
        ("$(PROJ_DIR)\\Out\\", "", "Out/demo_fw.map"),
        (".\\Objects\\", ".\\CustomList\\", "CustomList/demo_fw.map"),
    ],
)
def test_new09_keil_map_discovery_all_layouts(
    tmp_path: Path,
    output_dir: str,
    listing_path: str,
    map_rel_from_proj: str,
) -> None:
    proj = tmp_path / "demo.uvprojx"
    _write_minimal_uvprojx(proj, output_dir=output_dir, listing_path=listing_path)
    map_path = tmp_path / map_rel_from_proj
    map_path.parent.mkdir(parents=True, exist_ok=True)
    map_path.write_text(_SAMPLE_MAP, encoding="utf-8")

    parsed = parse_uvprojx_file(proj)
    tgt = parsed["targets"][0]
    assert tgt["output_directory"] == output_dir.replace("\\", "/")
    assert tgt["listing_path"] == listing_path.replace("\\", "/")

    res = analyze_project(path=tmp_path)
    mem = res["architecture"]["hardware_profile"]["memory_usage"]
    assert mem["map_available"] is True
    assert mem["flash_used_bytes"] == 25088
    assert mem["ram_used_bytes"] == 4096
    assert mem["map_file"] == map_rel_from_proj
    assert isinstance(mem["searched_paths"], list) and len(mem["searched_paths"]) >= 1
    assert res["sources"]["map_file"] is True


def test_new09_cubemx_mdk_arm_subdir_map_and_freshest_mtime(tmp_path: Path) -> None:
    # Standard CubeMX layout: <root>/Core/Src/main.c + <root>/MDK-ARM/demo.uvprojx
    (tmp_path / "Core" / "Src").mkdir(parents=True)
    proj = tmp_path / "MDK-ARM" / "demo.uvprojx"
    _write_minimal_uvprojx(proj, output_dir="demo\\", listing_path="demo\\", output_name="nonexistent_name")

    out_dir = tmp_path / "MDK-ARM" / "demo"
    out_dir.mkdir(parents=True, exist_ok=True)
    old_map = out_dir / "old_build.map"
    new_map = out_dir / "latest_build.map"
    old_map.write_text(_SAMPLE_MAP.replace("25088", "10240"), encoding="utf-8")
    new_map.write_text(_SAMPLE_MAP.replace("25088", "32768"), encoding="utf-8")
    now = time.time()
    os.utime(old_map, (now - 100, now - 100))
    os.utime(new_map, (now, now))

    res = analyze_project(path=tmp_path)
    mem = res["architecture"]["hardware_profile"]["memory_usage"]
    assert mem["map_available"] is True
    assert mem["map_file"] == "MDK-ARM/demo/latest_build.map"
    assert mem["flash_used_bytes"] == 32768


def test_new09_missing_map_emits_transparent_diagnostic(tmp_path: Path) -> None:
    proj = tmp_path / "demo.uvprojx"
    _write_minimal_uvprojx(proj, output_dir=".\\Output\\", listing_path=".\\List\\")

    res = analyze_project(path=tmp_path)
    mem = res["architecture"]["hardware_profile"]["memory_usage"]
    assert mem["map_available"] is False
    assert "Output" in mem["searched_paths"]
    assert "List" in mem["searched_paths"]

    diags = res["errors_and_readiness"]["diagnostics"]
    map_diags = [d for d in diags if d.get("code") == "MAP_NOT_FOUND"]
    assert len(map_diags) == 1
    assert map_diags[0]["severity"] == "INFO"
    assert "Output" in map_diags[0]["searched"]
    assert "List" in map_diags[0]["searched"]


def test_new09_unsafe_output_dir_traversal_blocked(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "demo_fw.map").write_text(_SAMPLE_MAP, encoding="utf-8")

    proj_dir = tmp_path / "proj"
    proj = proj_dir / "demo.uvprojx"
    _write_minimal_uvprojx(proj, output_dir="..\\outside\\", listing_path="..\\outside\\")

    parsed = parse_uvprojx_file(proj)
    assert any("outside" in p for p in parsed["unsafe_paths"])

    res = analyze_project(path=proj_dir)
    mem = res["architecture"]["hardware_profile"]["memory_usage"]
    assert mem["map_available"] is False


def test_v091_viewer_html_zoom_fab_and_external_links() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    viewer_html = (repo_root / "src" / "mcu_docs_mcp" / "static" / "viewer.html").read_text(encoding="utf-8")

    # Zoom controls moved to bottom-left floating pill inside .viewport-stage
    assert "viewport-stage" in viewer_html
    assert "zoom-fab" in viewer_html

    # External vendor buttons use data-ext-url + openLink bridge instead of raw sandbox-blocked target="_blank"
    assert "data-ext-url" in viewer_html
    assert "openLink" in viewer_html
    assert "https://documentation.espressif.com/zh/documentList?eol=false" in viewer_html
    assert "https://www.gigadevice.com.cn/technical-resource/mcu-resource-center" in viewer_html
    assert "https://www.stmcu.com.cn/Search?keyword=RM0090" in viewer_html
    assert "design_resource_detail" not in viewer_html
    assert "https://so.szlcsc.com/" in viewer_html
    assert "https://www.wch.cn/downloads/category/67.html" in viewer_html
    assert "ST 官网" not in viewer_html


def test_v091_manual_catalog_st_cn_only_and_web_viewer_open_link() -> None:
    portal_ids = [p["id"] for p in VENDOR_PORTALS]
    assert "st-mcu-cn" in portal_ids
    assert "st" not in portal_ids
    st_portal = next(p for p in VENDOR_PORTALS if p["id"] == "st-mcu-cn")
    assert st_portal["url"] == "https://www.stmcu.com.cn/Search?keyword=RM0090"
    for item in MANUAL_CATALOG:
        if item["vendor"] == "ST":
            assert item.get("cn_url", "").startswith("https://www.stmcu.com.cn/"), f"ST item {item['id']} missing cn_url"

    host_html = _build_host_shell_html("tok123", "zh-CN", "MCU Viewer")
    assert 'msg.method === "ui/open-link"' in host_html
    assert "openLinks" in host_html


def test_new09_keil4_proj_dir_macro_and_output_name_priority(tmp_path: Path) -> None:
    proj = tmp_path / "demo.uvprojx"
    _write_minimal_uvprojx(proj, output_dir="$PROJ_DIR$\\BuildOut\\", output_name="exact_target")
    out_dir = tmp_path / "BuildOut"
    out_dir.mkdir(parents=True)
    exact_map = out_dir / "exact_target.map"
    newer_other = out_dir / "other_newer.map"
    exact_map.write_text(_SAMPLE_MAP.replace("25088", "20480"), encoding="utf-8")
    newer_other.write_text(_SAMPLE_MAP.replace("25088", "40960"), encoding="utf-8")
    now = time.time()
    os.utime(exact_map, (now - 50, now - 50))
    os.utime(newer_other, (now, now))

    res = analyze_project(path=tmp_path)
    mem = res["architecture"]["hardware_profile"]["memory_usage"]
    assert mem["map_available"] is True
    assert mem["map_file"] == "BuildOut/exact_target.map"
    assert mem["flash_used_bytes"] == 20480


def test_new09_corrupt_or_empty_map_gracefully_degrades(tmp_path: Path) -> None:
    proj = tmp_path / "demo.uvprojx"
    _write_minimal_uvprojx(proj, output_dir=".\\Output\\")
    out_dir = tmp_path / "Output"
    out_dir.mkdir(parents=True)
    (out_dir / "demo_fw.map").write_bytes(b"")  # empty file must be skipped

    res = analyze_project(path=tmp_path)
    mem = res["architecture"]["hardware_profile"]["memory_usage"]
    assert mem["map_available"] is False
    assert any(d.get("code") == "MAP_NOT_FOUND" for d in res["errors_and_readiness"]["diagnostics"])


def test_new09_include_map_false_suppresses_map_diagnostic(tmp_path: Path) -> None:
    proj = tmp_path / "demo.uvprojx"
    _write_minimal_uvprojx(proj, output_dir=".\\Output\\")

    res = analyze_project(path=tmp_path, include_map=False)
    mem = res["architecture"]["hardware_profile"]["memory_usage"]
    assert mem["map_available"] is False
    assert not any(d.get("code") == "MAP_NOT_FOUND" for d in res["errors_and_readiness"]["diagnostics"])


def test_new09_unresolved_env_var_output_dir_does_not_crash(tmp_path: Path) -> None:
    proj = tmp_path / "demo.uvprojx"
    _write_minimal_uvprojx(proj, output_dir="$(CUSTOM_OUT)\\bins\\", listing_path="$(CUSTOM_LIST)\\")
    # Put fallback .map in root Objects/
    obj = tmp_path / "Objects"
    obj.mkdir()
    (obj / "demo_fw.map").write_text(_SAMPLE_MAP, encoding="utf-8")

    res = analyze_project(path=tmp_path)
    mem = res["architecture"]["hardware_profile"]["memory_usage"]
    assert mem["map_available"] is True
    assert mem["map_file"] == "Objects/demo_fw.map"


def test_v091_dsh_and_vscode_open_link_bridges_aligned() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    dsh_client = (repo_root / "dsh-plugin" / "client.js").read_text(encoding="utf-8")
    dsh_routes = (repo_root / "dsh-plugin" / "src" / "httpRoutes.js").read_text(encoding="utf-8")
    vscode_panel = (repo_root / "vscode-extension" / "src" / "viewerPanel.ts").read_text(encoding="utf-8")

    assert "/dsh-mcu-docs/open-external" in dsh_client
    assert "item.vendor === 'ST'" in dsh_client
    assert 'msg.method === "ui/open-link"' in dsh_routes
    assert "/open-external" in dsh_routes
    assert 'method === "ui/open-link"' in vscode_panel
    assert "openExternal" in vscode_panel


def test_v095_vscode_marketplace_manifest_and_version_sync() -> None:
    import json
    import subprocess
    import sys

    repo_root = Path(__file__).resolve().parents[1]
    vsc_pkg = json.loads((repo_root / "vscode-extension" / "package.json").read_text(encoding="utf-8"))
    assert vsc_pkg.get("galleryBanner", {}).get("color")
    kw = set(vsc_pkg.get("keywords", []))
    for required in ("stm32", "keil", "cubemx", "svd", "datasheet", "pdf", "hardfault", "mcp", "embedded", "gd32", "esp32"):
        assert required in kw, f"Missing high-weight VS Code Marketplace keyword: {required}"

    exp_menus = vsc_pkg["contributes"]["menus"]["explorer/context"]
    assert any(m["command"] == "mcuDocs.auditIoc" and ".uvprojx" in m["when"] for m in exp_menus)
    assert any(m["command"] == "mcuDocs.analyzeProject" and ".uvprojx" in m["when"] for m in exp_menus)

    proc = subprocess.run(
        [sys.executable, str(repo_root / "scripts" / "bump_version.py"), "--verify"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


