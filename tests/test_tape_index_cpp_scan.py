############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2026/11/30
# Last modified:   2026/11/30
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""The C++ scan behind TapeIndex.from_file against the Python scan.

With the C++ module, ``TapeIndex.from_file`` scans a file with the
function ``_tape_scan`` of the module; where the Python scan raises a
``TapeStructureError``, the C++ scan hands over to it. The index of both
scans must be the same -- materials, ZA/AWR, offsets, lengths, line
counts, the tape head, repeated sections and the source attributes --
and so must the errors, for the files of ``tests/testdata`` and for
damaged and edge-case tapes, with any ``chunk_bytes``. The Python scan
is forced by the private switch ``_FORCE_PYTHON_SCAN`` of the module
``endf_parserpy.tape.index`` (or the environment variable that sets
it). The tests that need the C++ module are skipped without it.
"""

import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

import endf_parserpy
from endf_parserpy import EndfFile, EndfParserPy, TapeIndex
from endf_parserpy.endf_recipes import get_tape_structure
from endf_parserpy.tape import index as tape_index
from endf_parserpy.tape.framing import _check_framing_and_index
from endf_parserpy.tape.records import _control_numbers
from test_tape_index_scan import SOURCES, _damaged, _lines, _tape

TESTDATA = Path(__file__).resolve().parent / "testdata"
TESTDATA_FILES = sorted(
    p for p in TESTDATA.rglob("*") if p.is_file() and p.suffix != ".json"
)
AM241 = TESTDATA / "gendf" / "am241_nuclide_production.gendf"


def _cpp_scan_function():
    tape_index._cpp_scan_function = tape_index._NOT_LOADED
    saved = tape_index._FORCE_PYTHON_SCAN
    tape_index._FORCE_PYTHON_SCAN = False
    try:
        return tape_index._cpp_tape_scan()
    finally:
        tape_index._FORCE_PYTHON_SCAN = saved


needs_cpp = pytest.mark.skipif(
    _cpp_scan_function() is None,
    reason="the C++ module with the function _tape_scan is not available",
)


@pytest.fixture
def python_scans(monkeypatch):
    """Count the runs of the Python scan of a file."""
    calls = []
    scan_file = tape_index._scan_file

    def counting(*args, **kwargs):
        calls.append(None)
        return scan_file(*args, **kwargs)

    monkeypatch.setattr(tape_index, "_scan_file", counting)
    return calls


def _canon(index):
    mats = []
    for m in index:
        secs = [(k, e.offset, e.length, e.line_count) for k, e in m.sections.items()]
        listed = [(k, e.offset, e.length, e.line_count) for k, e in m.section_list]
        mats.append(
            (
                m.position,
                m.mat,
                m.za,
                # repr: a NaN AWR compares equal
                repr(m.awr),
                m.byte_offset,
                m.byte_length,
                secs,
                m.has_repeated_sections,
                listed,
            )
        )
    return (
        index.tpid_line,
        index.tpid_offset,
        index.tpid_length,
        index.source,
        index.source_size,
        index.source_mtime_ns,
        mats,
    )


def _index(path, force_python, **kwargs):
    saved = tape_index._FORCE_PYTHON_SCAN
    tape_index._FORCE_PYTHON_SCAN = force_python
    try:
        return _canon(TapeIndex.from_file(path, **kwargs))
    except Exception as exc:
        return (type(exc).__name__, str(exc))
    finally:
        tape_index._FORCE_PYTHON_SCAN = saved


def _compare(path, **kwargs):
    """The index (or error) of both scans; assert that they are equal."""
    cpp = _index(path, False, **kwargs)
    python = _index(path, True, **kwargs)
    assert cpp == python, (path, kwargs)
    return cpp


def _is_error(result):
    return isinstance(result[0], str) and result[0].endswith("Error")


@needs_cpp
@pytest.mark.parametrize("path", TESTDATA_FILES, ids=lambda p: p.name)
def test_testdata_files(path, python_scans):
    gendf = get_tape_structure("gendf")
    for kwargs in (
        {},
        {"chunk_bytes": 4093},
        {"ignore_missing_tpid": True},
        {"tape_structure": gendf},
    ):
        del python_scans[:]
        result = _compare(path, **kwargs)
        if not _is_error(result):
            # a single Python scan: that of the comparison, no hand-over
            assert len(python_scans) == 1, (path, kwargs)


@needs_cpp
def test_well_formed_tapes_without_hand_over(tmp_path, python_scans):
    seps_mixed = [b"\n", b"\r\n", b"\n", b"\r\n"]
    tapes = {
        "mixed_widths": _tape(SOURCES),
        "crlf_per_material": _tape(SOURCES, seps_mixed),
        "crlf": _tape(SOURCES).replace(b"\n", b"\r\n"),
        "decay_repeated": _tape(SOURCES[1:2] * 40),
    }
    for name, data in tapes.items():
        path = tmp_path / f"{name}.endf"
        path.write_bytes(data)
        for chunk_bytes in (tape_index._DEFAULT_CHUNK_BYTES, 4093, 81, 50):
            del python_scans[:]
            result = _compare(path, chunk_bytes=chunk_bytes)
            assert not _is_error(result) and len(result[6]) > 1, name
            assert len(python_scans) == 1, (name, chunk_bytes)


@needs_cpp
def test_damaged_tapes(tmp_path):
    # two record widths, more records than a block of 100003 bytes holds
    tape = _tape(["tsl_Al.endf", "dec-094_Pu_244.endf"] * 2)
    path = tmp_path / "damaged.endf"
    for name, data in _damaged(tape):
        path.write_bytes(data)
        _compare(path)
        _compare(path, chunk_bytes=100003)
        _compare(path, ignore_missing_tpid=True)


@needs_cpp
def test_chunk_boundaries_inside_records(tmp_path):
    # blocks shorter than a record and blocks that end inside a record
    tape = _tape(SOURCES[1:2] * 3)
    path = tmp_path / "small.endf"
    for name, data in _damaged(tape):
        if not name.startswith(
            ("intact", "long", "two_records", "trunc", "crlf", "no_", "short")
        ):
            continue
        path.write_bytes(data)
        for chunk_bytes in (1, 50, 81, 82, 997):
            _compare(path, chunk_bytes=chunk_bytes)


def _write(path, lines, sep=b"\n", final=True):
    data = sep.join(lines) + (sep if final else b"")
    path.write_bytes(data)
    return path


@needs_cpp
def test_edge_cases(tmp_path, python_scans):
    lines = _lines("dec-094_Pu_244.endf")
    path = tmp_path / "edge.endf"
    # (records, separator, final separator, whether the C++ scan gives the
    # index; None if not asserted)
    cases = {
        # well-formed: the C++ scan gives the index
        "crlf": (lines, b"\r\n", True, True),
        "no_final_newline": (lines, b"\n", False, True),
        "no_final_newline_crlf": (lines, b"\r\n", False, True),
        "sequence_numbers": (
            [line[:75] + b"%5d" % (k % 100000) for k, line in enumerate(lines)],
            b"\n",
            True,
            True,
        ),
        "short_blank_lines": (
            [x for line in lines[:-2] for x in (line, b"", b" ", b"\t")] + lines[-2:],
            b"\n",
            True,
            True,
        ),
        "short_tpid": ([lines[0][:70]] + lines[1:], b"\n", True, True),
        "short_lines": (
            [line[:72] if k % 7 == 3 else line for k, line in enumerate(lines)],
            b"\n",
            True,
            None,
        ),
        "short_lines_70": (
            [line[:70] if k % 5 == 2 else line for k, line in enumerate(lines)],
            b"\n",
            True,
            None,
        ),
        "trailing_spaces": ([line + b"   " for line in lines], b"\n", True, True),
        "blank_lines_before_tpid": ([b"", b"   "] + lines, b"\n", True, True),
        "text_after_tend": (lines + [b"garbage"], b"\n", True, True),
        # malformed: the Python scan raises the error
        "no_tpid": (lines[1:], b"\n", True, False),
        "no_tend": (lines[:-1], b"\n", True, True),
        "no_mend_tend": (lines[:-2], b"\n", True, False),
        "empty": ([], b"\n", False, False),
        "blank_only": ([b"", b" " * 80], b"\n", True, False),
        "tpid_only": (lines[:1], b"\n", True, True),
        "truncated_last_line": (lines[:50] + [lines[50][:70]], b"\n", False, False),
    }
    for name, (records, sep, final, cpp_result) in cases.items():
        _write(path, records, sep, final)
        for kwargs in ({}, {"chunk_bytes": 81}):
            del python_scans[:]
            result = _compare(path, **kwargs)
            # one Python scan for the comparison, one more after a hand-over
            if cpp_result is not None:
                assert len(python_scans) == (1 if cpp_result else 2), name
                assert _is_error(result) != cpp_result, name


@needs_cpp
def test_missing_send_fend_mend_records(tmp_path):
    lines = _lines("dec-094_Pu_244.endf")
    path = tmp_path / "framing.endf"
    ctrl = [_control_numbers(line) for line in lines[1:]]
    kinds = {
        "send": lambda mat, mf, mt: mf > 0 and mt == 0,
        "fend": lambda mat, mf, mt: mat > 0 and mf == 0,
        "mend": lambda mat, mf, mt: (mat, mf, mt) == (0, 0, 0),
    }
    for kind, test in kinds.items():
        rows = [k + 1 for k, c in enumerate(ctrl) if test(*c)]
        assert rows, kind
        for row in (rows[0], rows[len(rows) // 2], rows[-1]):
            _write(path, lines[:row] + lines[row + 1 :])
            _compare(path)
            _compare(path, ignore_missing_tpid=True)
        # all of them
        _write(path, [l for k, l in enumerate(lines) if k not in set(rows)])
        _compare(path)


@needs_cpp
def test_malformed_control_fields(tmp_path):
    lines = _lines("dec-094_Pu_244.endf")
    path = tmp_path / "ctrl.endf"
    fields = [
        b" 9437 1451",  # shifted by one column
        b"9437 1 451",
        b"   0 0  0",
        b"  -1 0  0",
        b"9_37 1451",
        b"94_7 1_51",
        b"9437 1_1 ",
        b"+943 1451",
        b"-943 1451",
        b"9437+1451",
        b"9437-1451",
        b"\t943 1451",
        b"9437\x0b1451",
        b"9437 1 \x00 ",
        b"9437 1\xe9 1",
        b"943  1451",
        b"9437 1   ",
        b"    01451",
        b"9437 0 45",
        b"0000000000"[:9],
    ]
    for row in (0, 1, 2, 5, len(lines) // 2, len(lines) - 3, len(lines) - 2):
        for field in fields:
            damaged = list(lines)
            damaged[row] = damaged[row][:66] + field + damaged[row][75:]
            _write(path, damaged)
            _compare(path)
            _compare(path, ignore_missing_tpid=True)


@needs_cpp
def test_identifiers_of_the_head_record(tmp_path):
    lines = _lines("dec-094_Pu_244.endf")
    path = tmp_path / "head.endf"
    for c1, c2 in (
        (b" 9.424400+4", b" 2.420000+2"),
        (b" 9.4244D+04", b" 2.4200d2  "),
        (b"   94244   ", b"242        "),
        (b"           ", b"           "),
        (b"   x       ", b"  2.42e+2  "),
        (b" 9.424400-4", b"-2.420000+2"),
        (b"\xa09.4244e4\xa0", b"inf        "),
        (b"   9_4244  ", b"   nan     "),
    ):
        damaged = list(lines)
        damaged[1] = c1 + c2 + damaged[1][22:]
        _write(path, damaged)
        result = _compare(path)
        assert not _is_error(result)
    # a short first record of the material
    damaged = list(lines)
    damaged[1] = damaged[1][:15]
    _write(path, damaged)
    _compare(path)


@needs_cpp
def test_duplicate_and_repeated_sections(tmp_path, python_scans):
    gendf = get_tape_structure("gendf")
    # GENDF nuclide production: three sections MF3/MT102
    result = _compare(AM241)
    assert result[0] == "TapeStructureError" and "second time" in result[1]
    del python_scans[:]
    result = _compare(AM241, tape_structure=gendf)
    assert result[6][0][7]  # repeated sections
    assert len(python_scans) == 1  # no hand-over
    entry = TapeIndex.from_file(AM241, tape_structure=gendf)[0]
    assert entry.sections[(3, 102)] is entry.section_list[1][1]
    # a section repeated in an ENDF-6 tape, also with the tape structure
    # of gendf, which allows it
    lines = _lines("dec-094_Pu_244.endf")
    rows = [k for k, line in enumerate(lines) if line[70:75] == b" 8457"]
    first, after = rows[0], rows[-1] + 2
    path = tmp_path / "dup.endf"
    _write(path, lines[:after] + lines[first:after] + lines[after:])
    result = _compare(path)
    assert result[0] == "TapeStructureError" and "in lines" in result[1]
    result = _compare(path, tape_structure=gendf)
    assert result[6][0][7]
    _compare(path, tape_structure=gendf, chunk_bytes=81)
    # the same section in two materials is no repetition
    _write(path, lines[:-1] + lines[1:])
    result = _compare(path)
    assert len(result[6]) == 2 and not result[6][0][7]


@needs_cpp
def test_random_damage(tmp_path):
    # random changes of the control fields, short, deleted, repeated and
    # CRLF lines, truncated files, with random options (fixed seed)
    rng = random.Random(20261130)
    gendf = get_tape_structure("gendf")
    tapes = [
        _tape(["dec-094_Pu_244.endf", "tsl_Al.endf"])[:100000],
        AM241.read_bytes(),
    ]
    alphabet = b" 0123456789-+_\t\r\n\x00\xe9x"
    path = tmp_path / "random.endf"
    for _ in range(300):
        lines = rng.choice(tapes).split(b"\n")
        for _ in range(rng.randint(1, 8)):
            op = rng.random()
            k = rng.randrange(len(lines))
            if op < 0.5 and len(lines[k]) > 66:
                c = rng.randrange(66, min(len(lines[k]), 80))
                lines[k] = (
                    lines[k][:c] + bytes([rng.choice(alphabet)]) + lines[k][c + 1 :]
                )
            elif op < 0.65:
                lines[k] = lines[k][: rng.randrange(0, 90)]
            elif op < 0.8:
                del lines[k]
            elif op < 0.9:
                lines.insert(rng.randrange(len(lines)), lines[k])
            else:
                lines[k] = lines[k] + b"\r"
        data = b"\n".join(lines)
        if rng.random() < 0.3:
            data = data[: rng.randrange(len(data) + 1)]
        path.write_bytes(data)
        kwargs = {}
        if rng.random() < 0.5:
            kwargs["chunk_bytes"] = rng.choice([1, 7, 80, 81, 1000, 65536])
        if rng.random() < 0.3:
            kwargs["ignore_missing_tpid"] = True
        if rng.random() < 0.3:
            kwargs["tape_structure"] = gendf
        _compare(path, **kwargs)


@needs_cpp
def test_reads_are_bounded_by_chunk_bytes(tmp_path):
    # the C++ scan asks for at most chunk_bytes per read, more only for a
    # record longer than its buffer
    scan = _cpp_scan_function()
    lines = _lines("n_2925_29-Cu-63.endf")
    path = _write(tmp_path / "chunks.endf", lines)
    sizes = []
    with open(path, "rb") as fh:

        def readinto(view):
            sizes.append(len(view))
            return fh.readinto(view)

        result = scan(readinto, 1000, False, tape_index.SectionIndexEntry)
    assert result is not None
    assert max(sizes) <= 1000 and len(sizes) > os.path.getsize(path) // 1000
    long = list(lines)
    long[100] = long[100] + b" " * 5000
    path = _write(tmp_path / "long.endf", long)
    sizes = []
    with open(path, "rb") as fh:
        scan(readinto, 1000, False, tape_index.SectionIndexEntry)
    assert 1000 < max(sizes) <= 8000
    with pytest.raises(ValueError):
        scan(readinto, 0, False, tape_index.SectionIndexEntry)


@needs_cpp
def test_invalid_chunk_bytes_use_the_python_scan(tmp_path, python_scans):
    path = _write(tmp_path / "t.endf", _lines("dec-094_Pu_244.endf"))
    for chunk_bytes in (0, -1, True, 1.5):
        del python_scans[:]
        _compare(path, chunk_bytes=chunk_bytes)
        assert len(python_scans) == 2


@needs_cpp
def test_endf_file_uses_the_cpp_scan_with_the_python_parser(monkeypatch):
    calls = []
    scan = _cpp_scan_function()

    def counting(*args):
        calls.append(None)
        return scan(*args)

    monkeypatch.setattr(tape_index, "_FORCE_PYTHON_SCAN", False)
    monkeypatch.setattr(tape_index, "_cpp_scan_function", counting)
    path = TESTDATA / "dec-094_Pu_244.endf"
    with EndfFile(path, parser=EndfParserPy()) as ef:
        cpp = _canon(ef.index)
        sections = list(ef[0].sections())
    assert calls
    assert cpp == _index(path, True)
    monkeypatch.setattr(tape_index, "_FORCE_PYTHON_SCAN", True)
    with EndfFile(path, parser=EndfParserPy()) as ef:
        assert list(ef[0].sections()) == sections


@needs_cpp
@pytest.mark.parametrize("path", TESTDATA_FILES, ids=lambda p: p.name)
def test_framing_check_index_is_that_of_from_file(path, monkeypatch):
    # the scan of the framing check (endf-cli validate) stays in Python;
    # its index is that of TapeIndex.from_file with the C++ scan
    monkeypatch.setattr(tape_index, "_FORCE_PYTHON_SCAN", False)
    _, index, error = _check_framing_and_index(path)
    expected = _index(path, False)
    if index is None:
        assert expected == (type(error).__name__, str(error))
    else:
        assert _canon(index) == expected


def test_without_the_cpp_module(tmp_path, monkeypatch):
    # a module that cannot be imported: the Python scan, the same index
    path = _write(tmp_path / "t.endf", _lines("dec-094_Pu_244.endf"))
    expected = _index(path, True)
    monkeypatch.setattr(tape_index, "_FORCE_PYTHON_SCAN", False)
    monkeypatch.setattr(tape_index, "_CPP_SCAN_MODULE", "endf_parserpy._no_such_mod")
    monkeypatch.setattr(tape_index, "_cpp_scan_function", tape_index._NOT_LOADED)
    assert tape_index._cpp_tape_scan() is None
    assert _canon(TapeIndex.from_file(path)) == expected
    # a module without the function (built from an earlier version)
    monkeypatch.setattr(tape_index, "_CPP_SCAN_MODULE", "endf_parserpy.tape.records")
    monkeypatch.setattr(tape_index, "_cpp_scan_function", tape_index._NOT_LOADED)
    assert tape_index._cpp_tape_scan() is None
    assert _canon(TapeIndex.from_file(path)) == expected


def test_environment_variable_forces_the_python_scan(tmp_path):
    code = (
        "import endf_parserpy.tape.index as ti\n"
        "print(ti._FORCE_PYTHON_SCAN, ti._cpp_tape_scan() is None)\n"
    )
    env = dict(os.environ)
    pkg_root = str(Path(endf_parserpy.__file__).parent.parent)
    env["PYTHONPATH"] = os.pathsep.join(
        [pkg_root] + [p for p in [env.get("PYTHONPATH")] if p]
    )
    outputs = {}
    for value in ("1", "0", ""):
        env[tape_index._FORCE_PYTHON_SCAN_VARIABLE] = value
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, cwd=tmp_path, env=env
        )
        assert result.returncode == 0, result.stderr.decode()
        outputs[value] = result.stdout.decode().split()
    assert outputs["1"] == ["True", "True"]
    assert outputs["0"][0] == outputs[""][0] == "False"
