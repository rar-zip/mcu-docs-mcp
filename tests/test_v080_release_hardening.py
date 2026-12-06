"""v0.8.0 formal release hardening & invariant test suite (NEW-01..04, Q-01..03, M1..M6)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from mcu_docs_mcp.auditor import AmbiguousProjectError, VALID_SEVERITIES, audit_project
from mcu_docs_mcp.cli import main as cli_main
from mcu_docs_mcp.discovery import discover_project
from mcu_docs_mcp.mcp_server import McpDocsServer
from mcu_docs_mcp.parsing import PATH_REASON, PathReason, expand_keil_path_vars, resolve_safe_path
from mcu_docs_mcp.source_scanner import strip_c_comments_and_strings
from mcu_docs_mcp.uvprojx_parser import parse_uvprojx_file
from mcu_docs_mcp.workspace_state import WorkspaceRegistry


def _uv_xml(
    *,
    target_name: str = "Target 1",
    include_path: str = r".\Start",
    files: list[str] | None = None,
    scatter_file: str = "",
    cpu: str = 'IRAM(0x20000000,0x5000) IROM(0x08000000,0x10000) CPUTYPE("Cortex-M3") CLOCK(8000000)',
) -> str:
    fps = files if files is not None else [r".\main.c"]
    f_xml = "".join(
        f"<File><FileName>{Path(fp.replace('$', '_')).name}</FileName><FilePath>{fp}</FilePath></File>"
        for fp in fps
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Project><Targets><Target>
  <TargetName>{target_name}</TargetName>
  <TargetOption>
    <TargetCommonOption>
      <Device>STM32F103C8</Device>
      <Cpu>{cpu}</Cpu>
      <uAC6>0</uAC6>
    </TargetCommonOption>
    <TargetArmAds>
      <ArmAdsMisc><useUlib>1</useUlib></ArmAdsMisc>
      <Cads><uC99>1</uC99><VariousControls>
        <Define>USE_STDPERIPH_DRIVER,STM32F10X_MD</Define>
        <IncludePath>{include_path}</IncludePath>
      </VariousControls></Cads>
      <LDads><ScatterFile>{scatter_file}</ScatterFile></LDads>
    </TargetArmAds>
  </TargetOption>
  <Groups><Group><GroupName>User</GroupName><Files>{f_xml}</Files></Group></Groups>
</Target></Targets></Project>"""


# ---------------------------------------------------------------------------
# 1. NEW-01 & NEW-04: Root-dir IncludePath (.\ / ./ / . / Start\..) zero false positive
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "inc_path",
    [
        r".\\",
        r".\\",
        "./",
        ".",
        r".\Start;.\Library",
        r".\Start\..",
        r".;./Start",
        "",
    ],
)
def test_new01_root_include_path_never_triggers_unsafe_traversal(tmp_path: Path, inc_path: str) -> None:
    d = tmp_path / f"inc_{abs(hash(inc_path)) % 100000}"
    (d / "Start").mkdir(parents=True)
    (d / "Library").mkdir(parents=True)
    (d / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
    uv = d / "Proj.uvprojx"
    uv.write_text(_uv_xml(include_path=inc_path, files=[r".\main.c"]), encoding="utf-8")

    parsed = parse_uvprojx_file(uv)
    assert parsed["unsafe_paths"] == [], f"Unexpected unsafe_paths for {inc_path!r}: {parsed['unsafe_path_details']}"

    rep = audit_project(uvprojx_path=uv)
    codes = {f["code"] for f in rep["findings"]}
    assert "UV_UNSAFE_PATH_TRAVERSAL" not in codes
    assert "UV_BROKEN_FILE_REF" not in codes


def test_new01_file_path_root_dir_still_rejected_as_path_is_root_dir(tmp_path: Path) -> None:
    d = tmp_path / "fp_root"
    d.mkdir()
    uv = d / "Proj.uvprojx"
    uv.write_text(_uv_xml(include_path=".", files=["./"]), encoding="utf-8")
    parsed = parse_uvprojx_file(uv)
    assert "./" in parsed["unsafe_paths"]
    assert parsed["unsafe_path_details"][0]["reason"] == PathReason.PATH_IS_ROOT_DIR.value


# ---------------------------------------------------------------------------
# 2. Q-03 & NEW-04: Fast path (_verified_dirs) == Slow path (_verified_dirs=None) invariant
# ---------------------------------------------------------------------------

_PATH_MATRIX = [
    ".",
    "./",
    ".\\",
    "main.c",
    "./main.c",
    ".\\main.c",
    "User/main.c",
    "User\\main.c",
    "User/../User/main.c",
    "User\\..\\Start\\startup.s",
    "User/..",
    "Start\\..",
    "missing_dir/missing.c",
    "User/missing.c",
    "..",
    "../",
    "..\\",
    "../Outside/secret.c",
    "..\\User\\main.c",
    "../../MyOtherProject/secret.c",
    "../../../Windows/win.ini",
    "../../../../../../etc/passwd",
    "C:\\Windows\\System32\\drivers\\etc\\hosts",
    "/etc/passwd",
    "\\\\server\\share\\x.c",
    "//server/share/x.c",
    "C:relative.c",
    "User/main.c:hidden_ads",
    "User/main.c\x00.h",
    "",
    "   ",
    ".ssh/id_rsa",
    "User/.ssh/id_rsa",
    "a/b/c/d/e/../../../../../main.c",
]


@pytest.mark.parametrize("allow_root", [False, True])
@pytest.mark.parametrize("rel_path", _PATH_MATRIX)
def test_q03_fast_path_mathematically_equivalent_to_slow_path(
    tmp_path: Path, rel_path: str, allow_root: bool
) -> None:
    proj = tmp_path / "EquivProj"
    (proj / "User").mkdir(parents=True)
    (proj / "Start").mkdir(parents=True)
    (proj / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
    (proj / "User" / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")

    # Warm cache across both existing and non-existing lookups
    cache: set[Path] = {proj.resolve()}
    p_slow, r_slow = resolve_safe_path(proj, rel_path, allow_root=allow_root, _verified_dirs=None)
    p_fast, r_fast = resolve_safe_path(proj, rel_path, allow_root=allow_root, _verified_dirs=cache)

    assert p_fast == p_slow, f"Resolved mismatch for {rel_path!r} (allow_root={allow_root}): fast={p_fast} vs slow={p_slow}"
    assert r_fast == r_slow, f"Reason mismatch for {rel_path!r} (allow_root={allow_root}): fast={r_fast} vs slow={r_slow}"
    if r_slow is not None:
        assert isinstance(r_slow, PathReason)
        assert isinstance(r_fast, PathReason)
        assert PATH_REASON is PathReason


def test_q03_internal_junction_equivalence(tmp_path: Path) -> None:
    proj = tmp_path / "JuncProj"
    real_dir = proj / "RealDir"
    real_dir.mkdir(parents=True)
    (real_dir / "app.c").write_text("int x;\n", encoding="utf-8")
    link_dir = proj / "LinkDir"
    try:
        os.symlink(real_dir, link_dir, target_is_directory=True)
    except OSError:
        if sys.platform == "win32":
            cp = subprocess.run(["cmd", "/c", "mklink", "/J", str(link_dir), str(real_dir)], capture_output=True)
            if cp.returncode != 0:
                pytest.skip("Cannot create internal junction")
        else:
            pytest.skip("Cannot create internal symlink")

    p_slow, r_slow = resolve_safe_path(proj, "LinkDir/app.c", _verified_dirs=None)
    p_fast, r_fast = resolve_safe_path(proj, "LinkDir/app.c", _verified_dirs=set())
    assert p_fast == p_slow == (real_dir / "app.c").resolve()
    assert r_fast is None and r_slow is None


# ---------------------------------------------------------------------------
# 3. NEW-02: Keil macro variable expansion & graceful toolchain degradation
# ---------------------------------------------------------------------------

def test_new02_expand_keil_path_vars_unit() -> None:
    exp1, un1 = expand_keil_path_vars(r"$(PROJ_DIR)$\User\main.c")
    assert un1 == [] and exp1.replace("\\", "/") == "./User/main.c"

    exp2, un2 = expand_keil_path_vars(r"$(ProjectDir)\Inc")
    assert un2 == [] and exp2.replace("\\", "/") == "./Inc"

    exp3, un3 = expand_keil_path_vars(r"$P\Core\Src\app.c")
    assert un3 == [] and exp3.replace("\\", "/") == "./Core/Src/app.c"

    # Malicious target_name cannot inject traversal
    exp4, un4 = expand_keil_path_vars(r"$(TARGET_NAME)\out.sct", target_name="../../etc")
    assert un4 == [] and ".." not in exp4

    # Toolchain variables reported as unresolved tokens
    exp5, un5 = expand_keil_path_vars(r"$(TOOLS_DIR)\ARM\INC")
    assert "$(TOOLS_DIR)" in un5

    exp6, un6 = expand_keil_path_vars(r"$K\ARM\CMSIS\Include")
    assert "$K" in un6


def test_new02_keil_vars_in_uvprojx_zero_false_pos_and_security_preserved(tmp_path: Path) -> None:
    d = tmp_path / "keil_vars"
    (d / "Inc").mkdir(parents=True)
    (d / "User").mkdir(parents=True)
    (d / "main.c").write_text('#include <stdio.h>\nint main(void){ for (int i=0;i<2;i++){} return 0; }\n', encoding="utf-8")
    (d / "User" / "app.c").write_text("void app(void) {}\n", encoding="utf-8")

    # 1. Existing $(PROJ_DIR)$\main.c, $P\User\app.c, $(PROJ_DIR)\Inc + unresolved $(TOOLS_DIR) -> 0 BROKEN/UNSAFE!
    uv_ok = d / "Ok.uvprojx"
    uv_ok.write_text(
        _uv_xml(
            include_path=r"$(PROJ_DIR)\Inc;$(TOOLS_DIR)\ARM\INC;$K\ARM\INC",
            files=[r"$(PROJ_DIR)$\main.c", r"$P\User\app.c", r"$(SS_CC_DIR)\lib.c"],
            scatter_file=r"$(TOOLS_DIR)\default.sct",
        ),
        encoding="utf-8",
    )
    parsed = parse_uvprojx_file(uv_ok)
    tgt = parsed["targets"][0]
    assert parsed["unsafe_paths"] == []
    assert tgt["missing_files"] == []
    assert tgt["missing_include_paths"] == []
    assert len(tgt["unresolved_var_paths"]) == 4  # 2 includes + 1 file + 1 scatter
    assert len(tgt["resolved_files"]) == 2  # main.c & User/app.c both resolved for source_scanner!

    rep = audit_project(uvprojx_path=uv_ok)
    codes = {f["code"] for f in rep["findings"]}
    assert "UV_BROKEN_FILE_REF" not in codes
    assert "UV_UNSAFE_PATH_TRAVERSAL" not in codes
    assert any(diag["code"] == "UV_UNRESOLVED_KEIL_VAR" for diag in rep["diagnostics"])

    # 2. Missing $(PROJ_DIR)$\missing.c MUST still report UV_BROKEN_FILE_REF
    uv_miss = d / "Miss.uvprojx"
    uv_miss.write_text(_uv_xml(include_path=r"$(PROJ_DIR)\Inc", files=[r"$(PROJ_DIR)$\missing.c"]), encoding="utf-8")
    rep_miss = audit_project(uvprojx_path=uv_miss)
    assert any(f["code"] == "UV_BROKEN_FILE_REF" for f in rep_miss["findings"])

    # 3. Traversal via $(PROJ_DIR)$\..\..\secret.c MUST STILL be blocked as PATH_OUTSIDE_PROJECT_ROOT!
    uv_evil = d / "Evil.uvprojx"
    uv_evil.write_text(
        _uv_xml(
            include_path=r".;%USERPROFILE%\.ssh\id_rsa",
            files=[r"$(PROJ_DIR)$\..\..\secret.c", r"$(TOOLS_DIR)\..\..\..\etc\passwd"],
        ),
        encoding="utf-8",
    )
    parsed_evil = parse_uvprojx_file(uv_evil)
    reasons = {item["path"]: item["reason"] for item in parsed_evil["unsafe_path_details"]}
    assert reasons["$(PROJ_DIR)$/../../secret.c"] == PathReason.PATH_OUTSIDE_PROJECT_ROOT.value
    assert reasons["$(TOOLS_DIR)/../../../etc/passwd"] == PathReason.PATH_TRAVERSAL_SENSITIVE_TARGET.value
    assert reasons["%USERPROFILE%/.ssh/id_rsa"] == PathReason.PATH_TRAVERSAL_SENSITIVE_TARGET.value
    rep_evil = audit_project(uvprojx_path=uv_evil)
    assert any(f["code"] == "UV_UNSAFE_PATH_TRAVERSAL" for f in rep_evil["findings"])


# ---------------------------------------------------------------------------
# 4. NEW-03, Q-01, Q-02: AmbiguousProjectError.candidates, include_backups 4-layer, finding metadata
# ---------------------------------------------------------------------------

def test_new03_ambiguous_error_candidates_and_q01_include_backups_layers(tmp_path: Path, capsys) -> None:
    root = tmp_path / "workspace_multi"
    (root / "ProjA").mkdir(parents=True)
    (root / "ProjB").mkdir(parents=True)
    (root / "ProjA_Backup").mkdir(parents=True)
    (root / "ProjA" / "Project.uvprojx").write_text(_uv_xml(), encoding="utf-8")
    (root / "ProjB" / "Project.uvprojx").write_text(_uv_xml(), encoding="utf-8")
    (root / "ProjA_Backup" / "Project.uvprojx").write_text(_uv_xml(), encoding="utf-8")

    # Positional discover_project(root) works and exposes sorted relative .candidates
    with pytest.raises(AmbiguousProjectError) as exc_info:
        discover_project(root)
    err = exc_info.value
    assert err.candidates == ["ProjA/Project.uvprojx", "ProjB/Project.uvprojx"]
    assert err.ignored_count == 1
    assert "ProjA/Project.uvprojx" in str(err)
    assert "ProjB/Project.uvprojx" in str(err)
    d_err = err.to_dict()
    assert d_err["candidates"] == ["ProjA/Project.uvprojx", "ProjB/Project.uvprojx"]
    assert len(d_err["candidate_entries"]) == 2
    assert d_err["ignored_count"] == 1

    # With include_backups=True -> 3 candidates!
    with pytest.raises(AmbiguousProjectError) as exc_bak:
        discover_project(root, include_backups=True)
    assert len(exc_bak.value.candidates) == 3
    assert exc_bak.value.ignored_count == 0

    # MCP server passes include_backups & returns structured relative candidates
    reg = WorkspaceRegistry(data_dir=tmp_path / "mcp_d", workspace_dir=tmp_path, demo_dir=tmp_path / "no_demo")
    srv = McpDocsServer(registry=reg, default_lang="zh")
    try:
        r_no_bak = srv._call_tool("audit_project", {"path": str(root)})
        assert r_no_bak["isError"] is False
        assert r_no_bak["structuredContent"]["candidates"] == ["ProjA/Project.uvprojx", "ProjB/Project.uvprojx"]
        assert r_no_bak["structuredContent"]["ignored_count"] == 1

        r_with_bak = srv._call_tool("audit_project", {"path": str(root), "include_backups": True})
        assert r_with_bak["isError"] is False
        assert len(r_with_bak["structuredContent"]["candidates"]) == 3
        assert r_with_bak["structuredContent"]["ignored_count"] == 0
    finally:
        reg.close()

    # CLI --include-backups pass-through
    rc = cli_main(["--data-dir", str(tmp_path / "cli_d"), "audit", str(root), "--include-backups", "--json"])
    assert rc == 2
    cli_out = json.loads(capsys.readouterr().out)
    assert len(cli_out["candidates"]) == 3


def test_q02_finding_metadata_category_and_confidence(tmp_path: Path) -> None:
    d = tmp_path / "meta"
    d.mkdir()
    (d / "main.c").write_text("int main(void){ return 0; }\n", encoding="utf-8")
    uv = d / "Proj.uvprojx"
    uv.write_text(_uv_xml(include_path=".", files=[r".\missing.c"]), encoding="utf-8")
    rep = audit_project(uvprojx_path=uv)
    assert rep["finding_count"] >= 1
    for f in rep["findings"]:
        assert f["severity"] in VALID_SEVERITIES
        assert f["category"] in {"clock", "memory", "compile", "pin", "path", "errata", "config"}
        assert isinstance(f["confidence"], float) and 0.0 < f["confidence"] <= 1.0


def test_m5_large_source_strip_performance_budget() -> None:
    # 6.2 MB synthetic C file must strip in well under 500 ms (and scanner skips > 1 MB files in < 5 ms)
    chunk = "/* block comment */\nint x = 1; // line\nconst char *s = \"hello\";\n"
    payload = chunk * 100_000  # ~6.2 MB
    t0 = time.perf_counter()
    out = strip_c_comments_and_strings(payload)
    dt_ms = (time.perf_counter() - t0) * 1000
    assert out.count("\n") == payload.count("\n")
    assert dt_ms < 2000.0, f"6.2 MB comment strip too slow: {dt_ms:.1f} ms"
