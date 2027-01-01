############################################################
#
# Author(s):       YanBang Tang
# Email:           tangyanbang2022@163.com
# Creation date:   2027/01/01
# Last modified:   2027/01/01
# License:         MIT
# Copyright (c) 2027 International Atomic Energy Agency (IAEA)
#
############################################################

"""Tests for --explain in `endf-cli show` and `endf-cli convert`,
and edge-case handling in `EndfParserPy.explain`."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from endf_parserpy import (
    EndfParserCpp,
    EndfParserPy,
    parse_tape_file,
    write_tape_file,
)
from endf_parserpy.cli.actions.convert import _attach_descriptions_to_material

REPO = Path(__file__).resolve().parent.parent
TESTDATA = REPO / "tests" / "testdata"
CU = TESTDATA / "n_2925_29-Cu-63.endf"
ZN = TESTDATA / "n_3025_30-Zn-64.endf"
AM241_GENDF = TESTDATA / "gendf" / "am241_nuclide_production.gendf"

EXPLAIN_AWR = "ratio of the mass of the material to that of the neutron"


def run_cli(argv, cwd=None):
    env = {**os.environ, "PYTHONHASHSEED": "0"}
    return subprocess.run(
        [sys.executable, "-m", "endf_parserpy.cli.cmd", *argv],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="module")
def two_material_tape(tmp_path_factory):
    parser = EndfParserCpp()
    cu = parse_tape_file(CU, parser=parser)[0]
    zn = parse_tape_file(ZN, parser=parser)[0]
    path = tmp_path_factory.mktemp("explain_tape") / "tape.endf"
    write_tape_file([cu, zn], path, parser=parser, overwrite=True)
    return path


# --- EndfParserPy.explain edge cases ----------------------------------------


def test_explain_empty_paths_return_none(capsys):
    parser = EndfParserPy()
    parser.parsefile(CU, include=[(1, 451)])

    for empty in ("", "/", ()):
        assert parser.explain(empty, stdout=False) is None

    assert parser.explain("", stdout=True) is None
    out = capsys.readouterr().out
    assert "No description for `` available" in out


def test_explain_path_under_leaf_description_does_not_crash():
    parser = EndfParserPy()
    parser.parsefile(CU, include=[(1, 451)])

    assert parser.explain("1/451/MFx", stdout=False) == (
        "ENDF file number of the i-th section"
    )
    # Addressing an array index beneath a leaf description string must
    # cleanly return None rather than raising AttributeError.
    assert parser.explain("1/451/MFx/1", stdout=False) is None


# --- endf-cli show --explain ------------------------------------------------


def test_show_explain_section():
    result = run_cli(["show", "--explain", "3/2", str(CU)])
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()

    assert any(line.startswith("/MAT:") and "2925" in line for line in lines)
    assert any(line.startswith("/AWR:") and "62.389" in line for line in lines)
    assert any(f"# {EXPLAIN_AWR}" in line for line in lines)
    # Multi-line descriptions (e.g. QM) preserve blank comment lines cleanly
    assert any(line.strip() == "#" for line in lines)
    # No trailing whitespace on empty comment lines
    assert all(not line.endswith(" ") for line in lines)


def test_show_explain_subsection_and_array_container():
    sub = run_cli(["show", "--explain", "3/2/xstable", str(CU)])
    assert sub.returncode == 0, sub.stderr
    assert "list of incident energies (eV)" in sub.stdout
    assert "list of cross sections (barn)" in sub.stdout

    arr = run_cli(["show", "--explain", "1/451/MFx", str(CU)])
    assert arr.returncode == 0, arr.stderr
    first_line = arr.stdout.splitlines()[0]
    assert first_line == "# ENDF file number of the i-th section"


def test_show_explain_scalar_and_multimaterial(two_material_tape):
    scalar = run_cli(["show", "--explain", "3/2/AWR", str(CU)])
    assert scalar.returncode == 0, scalar.stderr
    assert scalar.stdout.splitlines() == [
        "62.389",
        f"# {EXPLAIN_AWR}",
    ]

    multi = run_cli(["show", "--explain", "#1/1/451/AWR", str(two_material_tape)])
    assert multi.returncode == 0, multi.stderr
    assert EXPLAIN_AWR in multi.stdout


def test_show_explain_directory_levels_and_gendf():
    mat_dir = run_cli(["show", "--explain", "#0", str(CU)])
    assert mat_dir.returncode == 0, mat_dir.stderr
    assert "sections (MF/MT):" in mat_dir.stdout

    mf_dir = run_cli(["show", "--explain", "3", str(CU)])
    assert mf_dir.returncode == 0, mf_dir.stderr
    assert "MF=3 sections (MT):" in mf_dir.stdout

    gendf = run_cli(
        ["show", "--explain", "--endf_format", "gendf", "3/102#2", str(AM241_GENDF)]
    )
    assert gendf.returncode == 0, gendf.stderr
    assert "ZAM of the product for nuclide production" in gendf.stdout


# --- endf-cli convert --to json --explain -----------------------------------


def test_convert_explain_rejected_for_endf_target(tmp_path):
    json_path = tmp_path / "cu.json"
    res_json = run_cli(["convert", "--to", "json", str(CU), str(json_path)])
    assert res_json.returncode == 0, res_json.stderr

    out_endf = tmp_path / "out.endf"
    res_bad = run_cli(
        ["convert", "--to", "endf", "--explain", str(json_path), str(out_endf)]
    )
    assert res_bad.returncode == 1
    assert "--explain can only be used with --to json" in res_bad.stderr
    assert "Traceback" not in res_bad.stderr
    assert not out_endf.exists()


@pytest.mark.parametrize("extra_opts", [[], ["--array_type", "list"]])
@pytest.mark.parametrize("write_opts", [[], ["--no-cpp"]])
def test_convert_explain_json_structure_and_roundtrip(tmp_path, extra_opts, write_opts):
    json_path = tmp_path / "cu_explained.json"
    rt_path = tmp_path / "cu_roundtrip.endf"

    res = run_cli(
        ["convert", "--to", "json", "--explain", *extra_opts, str(CU), str(json_path)]
    )
    assert res.returncode == 0, res.stderr

    data = json.loads(json_path.read_text())
    mf1_451 = data["1"]["451"]
    keys_451 = list(mf1_451.keys())
    # Sibling <var>-description sits right after <var> at the same level
    assert mf1_451["AWR-description"] == EXPLAIN_AWR
    assert keys_451.index("AWR-description") == keys_451.index("AWR") + 1
    assert mf1_451["MFx-description"] == "ENDF file number of the i-th section"
    if isinstance(mf1_451["MFx"], dict):
        assert not any(k.endswith("-description") for k in mf1_451["MFx"])

    xstable = data["3"]["2"]["xstable"]
    assert "list of incident energies (eV)" in xstable["E-description"]
    assert "list of cross sections (barn)" in xstable["xs-description"]

    # Wildcard subsection descriptions (e.g. MF6 subsection/*/ZAP)
    if "6" in data:
        first_mt6 = next(iter(data["6"].values()))
        subsec = first_mt6["subsection"]
        first_prod = subsec["1"] if isinstance(subsec, dict) else subsec[0]
        assert "ZAP-description" in first_prod

    # Round-trip back to ENDF-6 ignores all *-description fields cleanly
    res_rt = run_cli(
        [
            "convert",
            "--to",
            "endf",
            *extra_opts,
            *write_opts,
            str(json_path),
            str(rt_path),
        ]
    )
    assert res_rt.returncode == 0, res_rt.stderr

    cmp_res = run_cli(["compare", str(CU), str(rt_path)])
    assert cmp_res.returncode == 0, (cmp_res.stdout, cmp_res.stderr)


def test_convert_explain_multimaterial_and_gendf_roundtrip(tmp_path, two_material_tape):
    tape_json = tmp_path / "tape.json"
    tape_rt = tmp_path / "tape_rt.endf"
    res = run_cli(
        ["convert", "--to", "json", "--explain", str(two_material_tape), str(tape_json)]
    )
    assert res.returncode == 0, res.stderr
    payload = json.loads(tape_json.read_text())
    assert isinstance(payload, list) and len(payload) == 2
    assert payload[0]["1"]["451"]["AWR-description"] == EXPLAIN_AWR
    assert payload[1]["1"]["451"]["AWR-description"] == EXPLAIN_AWR

    res_rt = run_cli(["convert", "--to", "endf", str(tape_json), str(tape_rt)])
    assert res_rt.returncode == 0, res_rt.stderr
    assert run_cli(["compare", str(two_material_tape), str(tape_rt)]).returncode == 0

    gendf_json = tmp_path / "am241.json"
    gendf_rt = tmp_path / "am241_rt.gendf"
    res_g = run_cli(
        [
            "convert",
            "--endf_format",
            "gendf",
            "--to",
            "json",
            "--explain",
            str(AM241_GENDF),
            str(gendf_json),
        ]
    )
    assert res_g.returncode == 0, res_g.stderr
    g_payload = json.loads(gendf_json.read_text())
    # List-form material carries descriptions inside each parsed section dict
    sec_3_102 = [s for s in g_payload[0] if isinstance(s, dict) and s.get("MF") == 3][0]
    assert "ZAM of the product" in sec_3_102["IZAM-description"]

    res_grt = run_cli(
        [
            "convert",
            "--endf_format",
            "gendf",
            "--to",
            "endf",
            str(gendf_json),
            str(gendf_rt),
        ]
    )
    assert res_grt.returncode == 0, res_grt.stderr
    cmp_g = run_cli(
        ["compare", "--endf_format", "gendf", str(AM241_GENDF), str(gendf_rt)]
    )
    assert cmp_g.returncode == 0, (cmp_g.stdout, cmp_g.stderr)


def test_branch_dependent_descriptions_isolated_per_material(tmp_path):
    from endf_parserpy.cli.actions.convert import _convert_to_json

    recipes = {
        0: {0: "[MAT, 0, 0/ TAPEDESCR]TEXT\n"},
        3: {
            1: """
            [MAT, 3, 1/ 0.0, 0.0, LS, 0, 0, 0]HEAD
            if LS == 0:
                # var F: asymmetric matrix elements
                [MAT, 3, 1/ F, 0.0, 0, 0, 0, 0]CONT
            elif LS == 1:
                # var F: symmetric matrix elements
                [MAT, 3, 1/ F, 0.0, 0, 0, 0, 0]CONT
            endif
            SEND
            """
        },
    }
    parser = EndfParserPy(recipes=recipes)
    mat0 = {
        0: {0: {"MAT": 1, "MF": 0, "MT": 0, "TAPEDESCR": "T"}},
        3: {1: {"MAT": 100, "MF": 3, "MT": 1, "LS": 0, "F": 1.5}},
    }
    mat1 = {
        0: {0: {"MAT": 1, "MF": 0, "MT": 0, "TAPEDESCR": "T"}},
        3: {1: {"MAT": 200, "MF": 3, "MT": 1, "LS": 1, "F": 2.5}},
    }
    tape_path = tmp_path / "branch_tape.endf"
    json_path = tmp_path / "branch_tape.json"
    write_tape_file([mat0, mat1], tape_path, parser=parser, overwrite=True)

    ret = _convert_to_json(parser, tape_path, json_path, {"indent": 2}, explain=True)
    assert ret == 0
    payload = json.loads(json_path.read_text())
    assert payload[0]["3"]["1"]["F-description"] == "asymmetric matrix elements"
    assert payload[1]["3"]["1"]["F-description"] == "symmetric matrix elements"
