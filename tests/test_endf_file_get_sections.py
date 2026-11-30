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

"""MaterialView.get_sections against per-section access.

``material.get_sections(include)`` parses several sections of a material
with one call of the parser. Its result must be that of
``material[mf, mt]`` for every selected section, in the order of
``material.sections()``: the same values and views (frozen under
``check_edits="eager"``, live under ``"deferred"``), the same cache state
afterwards, the same :class:`SectionParseError` for a failing section
(``on_error="mark"`` and ``"raise"``) and the same warnings about
tolerated mismatches, with the lines of the file. The tests compare two
:class:`EndfFile` objects of the same file, one read with
``get_sections`` and one section by section.
"""

import shutil
import warnings
from pathlib import Path

import pytest

from endf_parserpy import EndfFile, EndfParserBase, EndfParserCpp, EndfParserPy
from endf_parserpy.tape import (
    AmbiguousSectionError,
    SectionParseError,
    StaleSourceError,
)
from endf_parserpy.tape.endf_file import EndfFile as _EndfFile, FailedSection
from endf_parserpy.tape.views import (
    _FrozenMapping,
    _FrozenSequence,
    _LiveMapping,
    _LiveSequence,
)
from endf_parserpy.utils.accessories import recursive_equality_check


TESTDATA = Path(__file__).parent / "testdata"
CU = TESTDATA / "n_2925_29-Cu-63.endf"
ZN = TESTDATA / "n_3025_30-Zn-64.endf"
ENDF_FILES = sorted(TESTDATA.glob("*.endf"))
GENDF_FILES = sorted((TESTDATA / "gendf").iterdir())
MALFORMED = TESTDATA / "malformed_endf" / "jeff33_13-Al-27g_mf4_mt2.endf"


def _cpp_available():
    try:
        EndfParserCpp()
    except Exception:
        return False
    return True


CPP = _cpp_available()
needs_cpp = pytest.mark.skipif(not CPP, reason="the C++ parser is not available")

# the parsers: (name, kind, keyword arguments)
PARSERS = [
    pytest.param("python", {}, id="py-dict"),
    pytest.param("python", {"array_type": "numpy"}, id="py-numpy"),
    pytest.param("cpp", {}, id="cpp-dict", marks=needs_cpp),
    pytest.param("cpp", {"array_type": "list"}, id="cpp-list", marks=needs_cpp),
    pytest.param("cpp", {"array_type": "numpy"}, id="cpp-numpy", marks=needs_cpp),
]


def _parser(kind, **kwargs):
    cls = EndfParserPy if kind == "python" else EndfParserCpp
    return cls(**kwargs)


# --------------------------------------------------------------------------
# the comparison
# --------------------------------------------------------------------------


def _plain(value):
    return value.detach() if hasattr(value, "detach") else value


def _equal(a, b):
    if isinstance(a, FailedSection) or isinstance(b, FailedSection):
        return (
            type(a) is type(b)
            and repr(a) == repr(b)
            and str(a.exception) == str(b.exception)
            and a.raw_lines == b.raw_lines
        )
    return recursive_equality_check(_plain(a), _plain(b), set())


def _selected(material, include):
    """The keys that include selects, in the order of the material."""
    keys = material.sections()
    if include is None:
        return keys
    if isinstance(include, int):
        include = (include,)
    sel = [e if isinstance(e, int) else tuple(e) for e in include]
    return [k for k in keys if k[0] in sel or k in sel]


def _warnings_of(records):
    return [
        (w.category, str(w.message), getattr(w.message, "mismatches", None))
        for w in records
    ]


def _error_of(exc):
    if exc is None:
        return None
    return (
        type(exc),
        str(exc),
        getattr(exc, "line", None),
        getattr(exc, "detail", None),
        getattr(exc, "mf", None),
        getattr(exc, "mt", None),
        repr(exc.__cause__),
    )


def _batched(material, include):
    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        try:
            return material.get_sections(include), None, _warnings_of(records)
        except SectionParseError as exc:
            return None, exc, _warnings_of(records)


def _one_by_one(material, include, on_error):
    result = {}
    error = None
    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        for key in _selected(material, include):
            try:
                result[key] = material[key]
            except SectionParseError as exc:
                if error is None:
                    error = exc
                if on_error == "raise":
                    break
    return (result if error is None else None), error, _warnings_of(records)


def _cache_state(endf_file):
    cache = endf_file._section_cache
    return {key: section for key, section in cache._strong.items()}


def _compare_files(a, b, include, on_error):
    """Read every material of ``a`` with get_sections and of ``b`` section
    by section; compare the results, errors, warnings and caches. Returns
    the numbers of errors and of warnings."""
    assert len(a) == len(b)
    errors = nwarnings = 0
    for ma, mb in zip(a, b):
        ra, ea, wa = _batched(ma, include)
        rb, eb, wb = _one_by_one(mb, include, on_error)
        assert _error_of(ea) == _error_of(eb)
        assert wa == wb
        errors += ea is not None
        nwarnings += len(wa)
        if ea is None:
            assert list(ra) == list(rb)
            for key in ra:
                assert type(ra[key]) is type(rb[key])
                assert _equal(ra[key], rb[key]), key
    ca, cb = _cache_state(a), _cache_state(b)
    assert set(ca) == set(cb)
    for key in ca:
        assert _equal(ca[key][0], cb[key][0]), key
        assert ca[key][1] == cb[key][1]
    return errors, nwarnings


def _open_pair(path, make_parser, **kwargs):
    return (
        EndfFile(path, parser=make_parser(), **kwargs),
        EndfFile(path, parser=make_parser(), **kwargs),
    )


@pytest.fixture
def batch_calls(monkeypatch):
    """Count the calls of the parser with several sections, and the calls
    that did not give their sections (each of them then parsed alone)."""
    calls = {"batched": 0, "alone": 0}
    original = _EndfFile._parse_batch

    def counting(self, position, keys):
        found = original(self, position, keys)
        calls["batched" if found is not None else "alone"] += 1
        return found

    monkeypatch.setattr(_EndfFile, "_parse_batch", counting)
    return calls


# --------------------------------------------------------------------------
# every section of every test file
# --------------------------------------------------------------------------


@pytest.mark.parametrize("kind, kwargs", PARSERS)
@pytest.mark.parametrize("path", ENDF_FILES, ids=lambda p: p.name)
@pytest.mark.parametrize("check_edits", ["eager", "deferred"])
def test_every_section_equals_getitem(path, kind, kwargs, check_edits, batch_calls):
    a, b = _open_pair(path, lambda: _parser(kind, **kwargs), check_edits=check_edits)
    _compare_files(a, b, None, "mark")
    assert batch_calls["batched"] >= 1
    assert batch_calls["alone"] == 0


@pytest.mark.parametrize("kind, kwargs", PARSERS)
@pytest.mark.parametrize("path", [CU, ZN], ids=lambda p: p.name)
def test_every_mf_equals_getitem(path, kind, kwargs):
    a, b = _open_pair(path, lambda: _parser(kind, **kwargs))
    for mf in sorted({key[0] for key in b[0].sections()}):
        _compare_files(a, b, mf, "mark")


@pytest.mark.parametrize("kind", ["python", pytest.param("cpp", marks=needs_cpp)])
def test_malformed_file(kind):
    # a file without a tape head, read with ignore_missing_tpid
    a, b = _open_pair(
        MALFORMED,
        lambda: _parser(kind, ignore_missing_tpid=True),
        ignore_missing_tpid=True,
    )
    _compare_files(a, b, None, "mark")


@pytest.mark.parametrize("kind", ["python", pytest.param("cpp", marks=needs_cpp)])
@pytest.mark.parametrize("path", GENDF_FILES, ids=lambda p: p.name)
def test_gendf_files(path, kind):
    a, b = _open_pair(path, lambda: _parser(kind, endf_format="gendf"))
    for mb in b:
        keys = mb.sections()
        repeated = {k for k in keys if keys.count(k) > 1}
        for mf in sorted({k[0] for k in keys}):
            if any(k[0] == mf for k in repeated):
                continue
            _compare_files(a, b, mf, "mark")
        if not repeated:
            _compare_files(a, b, None, "mark")


# --------------------------------------------------------------------------
# a multi-material tape with failing sections and tolerated mismatches
# --------------------------------------------------------------------------


def _lines(path):
    with open(path, newline="") as fh:
        return fh.read().split("\n")[:-1]


def _set_field(line, index, text):
    start = 11 * index
    return line[:start] + text.rjust(11) + line[start + 11 :]


def _damaged_tape(tmp_path, crlf=False):
    """Cu-63 and Zn-64 on one tape, with damaged MF=3 sections: in some,
    a field given as 0 in the recipe is 1 (a zero mismatch, an error
    without ignore_zero_mismatch); in others, a number of a data record
    is not a number (an error in any case)."""
    cu, zn = _lines(CU), _lines(ZN)
    lines = cu[:-1] + zn[1:]
    zero_mismatch = {(2925, 2), (2925, 16), (3025, 4), (3025, 51)}
    garbage = {(2925, 4), (3025, 16), (3025, 102)}
    out = []
    previous = None
    for line in lines:
        mat, mf, mt = int(line[66:70]), int(line[70:72]), int(line[72:75])
        first = (mat, mf, mt) != previous
        previous = (mat, mf, mt)
        if mf == 3 and first and (mat, mt) in zero_mismatch:
            line = _set_field(line, 3, "1")
        elif mf == 3 and (mat, mt) in garbage and not first:
            garbage.discard((mat, mt))
            line = _set_field(line, 0, "x.xxxx+xx")
        out.append(line)
    path = tmp_path / ("damaged_crlf.endf" if crlf else "damaged.endf")
    with open(path, "w", newline="") as fh:
        fh.write(("\r\n" if crlf else "\n").join(out) + ("\r\n" if crlf else "\n"))
    return path


@pytest.mark.parametrize("kind, kwargs", PARSERS)
@pytest.mark.parametrize("on_error", ["mark", "raise"])
@pytest.mark.parametrize("tolerate", [False, True], ids=["strict", "tolerant"])
def test_damaged_multi_material_tape(
    tmp_path, kind, kwargs, on_error, tolerate, batch_calls
):
    path = _damaged_tape(tmp_path)
    opts = dict(kwargs, ignore_zero_mismatch=tolerate)
    a, b = _open_pair(path, lambda: _parser(kind, **opts), on_error=on_error)
    assert len(a) == 2
    errors, nwarnings = _compare_files(a, b, 3, on_error)
    # both materials have a failing MF=3 section
    assert errors == 2
    if tolerate and on_error == "mark":
        assert nwarnings == 4
    assert batch_calls["alone"] == 2
    # the sections of the other MFs, and all sections
    _compare_files(a, b, [1, 4, (6, 16)], on_error)
    _compare_files(a, b, None, on_error)


@needs_cpp
@pytest.mark.parametrize("on_error", ["mark", "raise"])
def test_damaged_crlf_tape(tmp_path, on_error):
    # CRLF line endings: the sections are read one by one into the tape
    path = _damaged_tape(tmp_path, crlf=True)
    a, b = _open_pair(
        path, lambda: EndfParserCpp(ignore_zero_mismatch=True), on_error=on_error
    )
    _compare_files(a, b, 3, on_error)


@needs_cpp
def test_tolerated_mismatches_name_the_file_lines(tmp_path, batch_calls):
    path = _damaged_tape(tmp_path)
    # only the zero mismatches, no failing section
    lines = _lines(path)
    with open(CU, newline="") as fh:
        cu = fh.read().split("\n")[:-1]
    with open(ZN, newline="") as fh:
        zn = fh.read().split("\n")[:-1]
    clean = cu[:-1] + zn[1:]
    for i, line in enumerate(lines):
        if "x.xxxx+xx" in line:
            lines[i] = clean[i]
    with open(path, "w", newline="") as fh:
        fh.write("\n".join(lines) + "\n")
    a = EndfFile(path, parser=EndfParserCpp(ignore_zero_mismatch=True))
    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        a[1].get_sections(3)
    assert batch_calls == {"batched": 1, "alone": 0}
    found = [w.message for w in records]
    assert [m.mismatches[0].mt for m in found] == [4, 51]
    for message in found:
        (m,) = message.mismatches
        # the line of the file with the damaged HEAD record
        assert lines[m.line - 1][70:75] == f"{3:2d}{m.mt:3d}"
        assert lines[m.line - 1][33:44].strip() == "1"
        assert lines[m.line - 2][72:75] == "  0"  # the SEND before it
        assert f"line {m.line}:" in str(message)
    # the same warnings as section by section, for both parsers
    for kind in ("python", "cpp"):
        a, b = _open_pair(path, lambda: _parser(kind, ignore_zero_mismatch=True))
        errors, nwarnings = _compare_files(a, b, 3, "mark")
        assert (errors, nwarnings) == (0, 4)
    assert batch_calls["alone"] == 0


@needs_cpp
def test_failed_batch_parses_alone(tmp_path, batch_calls):
    path = _damaged_tape(tmp_path)
    make = lambda: EndfParserCpp(ignore_zero_mismatch=False)  # noqa: E731
    a, b = _open_pair(path, make, on_error="mark")
    with pytest.raises(SectionParseError) as info:
        a[0].get_sections(3)
    assert (info.value.mf, info.value.mt) == (3, 2)
    assert batch_calls["alone"] == 1
    # every other MF=3 section is parsed and cached, the failing ones marked
    for key in a[0].sections():
        if key[0] != 3:
            continue
        if key[1] in (2, 4, 16):
            with pytest.raises(SectionParseError):
                a[0][key]
        else:
            assert _equal(a[0][key], b[0][key])
        assert (0, *key) in a._section_cache


@needs_cpp
def test_raise_stops_at_the_failing_section(tmp_path):
    path = _damaged_tape(tmp_path)
    parser = EndfParserCpp(ignore_zero_mismatch=False)
    a = EndfFile(path, parser=parser, on_error="raise")
    with pytest.raises(SectionParseError) as info:
        a[0].get_sections(3)
    assert (info.value.mf, info.value.mt) == (3, 2)
    assert (0, 3, 1) in a._section_cache
    assert (0, 3, 2) not in a._section_cache
    assert (0, 3, 3) not in a._section_cache


# --------------------------------------------------------------------------
# batches, parsers and caches
# --------------------------------------------------------------------------


@needs_cpp
@pytest.mark.parametrize("nbytes", [1, 5000, 100000])
def test_small_batches(monkeypatch, nbytes, batch_calls):
    monkeypatch.setattr(_EndfFile, "_BATCH_BYTES", nbytes)
    a, b = _open_pair(CU, lambda: EndfParserCpp())
    _compare_files(a, b, None, "mark")
    if nbytes == 1:
        # one section per call: parsed by _get_section, not as a batch
        assert batch_calls == {"batched": 0, "alone": 0}
    else:
        assert batch_calls["batched"] > 1


@needs_cpp
@pytest.mark.parametrize(
    "kwargs",
    [{"ignore_send_records": True}],
)
def test_parser_options_parse_each_section_alone(kwargs, batch_calls):
    a, b = _open_pair(CU, lambda: EndfParserCpp(**kwargs))
    _compare_files(a, b, 3, "mark")
    assert batch_calls == {"batched": 0, "alone": 0}


@needs_cpp
def test_ignore_send_records_with_validate_control_records(batch_calls):
    make = lambda: EndfParserCpp(  # noqa: E731
        ignore_send_records=True, validate_control_records=True
    )
    a, b = _open_pair(CU, make)
    _compare_files(a, b, 3, "mark")
    assert batch_calls["batched"] == 1


@needs_cpp
def test_material_form_list(batch_calls):
    a, b = _open_pair(CU, lambda: EndfParserCpp(material_form="list"))
    _compare_files(a, b, None, "mark")
    assert batch_calls == {"batched": 1, "alone": 0}


def test_other_parser_parses_each_section_alone(batch_calls):
    class OtherParser(EndfParserBase):
        # an EndfParserBase that delegates to EndfParserPy
        def __init__(self):
            self._inner = EndfParserPy()
            self.tape_structure = self._inner.tape_structure

        def parse(self, *args, **kwargs):
            return self._inner.parse(*args, **kwargs)

        def parsefile(self, *args, **kwargs):
            return self._inner.parsefile(*args, **kwargs)

        def write(self, *args, **kwargs):
            return self._inner.write(*args, **kwargs)

        def writefile(self, *args, **kwargs):
            return self._inner.writefile(*args, **kwargs)

    a, b = _open_pair(TESTDATA / "dec-094_Pu_244.endf", OtherParser)
    _compare_files(a, b, None, "mark")
    assert batch_calls == {"batched": 0, "alone": 0}


@needs_cpp
def test_cache_is_filled_and_used(batch_calls):
    a = EndfFile(CU, parser=EndfParserCpp())
    sections = a[0].get_sections(3)
    assert batch_calls["batched"] == 1
    for key, view in sections.items():
        assert (0, *key) in a._section_cache
        # material[mf, mt] returns the cached section
        assert a[0][key]._target is view._target
    # a second call parses nothing
    again = a[0].get_sections([3, (1, 451)])
    assert batch_calls["batched"] == 1
    assert again[3, 1]._target is sections[3, 1]._target
    assert list(again)[0] == (1, 451)


@needs_cpp
def test_tiny_cache_keeps_the_views(batch_calls):
    a, b = _open_pair(CU, lambda: EndfParserCpp(), parsed_cache_bytes=1)
    _compare_files(a, b, 3, "mark")
    sections = a[0].get_sections(3)
    assert all(isinstance(v, _FrozenMapping) for v in sections.values())


@needs_cpp
def test_views_follow_check_edits():
    eager = EndfFile(CU, parser=EndfParserCpp())
    deferred = EndfFile(CU, parser=EndfParserCpp(), check_edits="deferred")
    for view in eager[0].get_sections([1, 3]).values():
        assert isinstance(view, (_FrozenMapping, _FrozenSequence))
    sections = deferred[0].get_sections(3)
    for view in sections.values():
        assert isinstance(view, (_LiveMapping, _LiveSequence))
    # a live view writes through, as one of material[mf, mt]
    sections[3, 1]["AWR"] = 1.5
    assert deferred[0][3, 1]["AWR"] == 1.5
    assert deferred[0].is_modified


# --------------------------------------------------------------------------
# edited, added, deleted and inserted sections
# --------------------------------------------------------------------------


@needs_cpp
@pytest.mark.parametrize("check_edits", ["eager", "deferred"])
def test_edited_sections_are_returned_as_they_are(check_edits, batch_calls):
    parser = EndfParserCpp()
    a = EndfFile(CU, parser=parser, check_edits=check_edits)
    b = EndfFile(CU, parser=parser, check_edits=check_edits)
    edited = b[0][3, 1].detach()
    edited["AWR"] = 62.5
    raw = list(b[0].to_tape_dict()[3][2])
    a[0][3, 1] = edited
    a[0][3, 2] = raw  # a raw section (list of lines)
    del a[0][3, 3]
    sections = a[0].get_sections(3)
    assert (3, 3) not in sections
    assert sections[3, 1]["AWR"] == 62.5
    assert _equal(sections[3, 1], edited)
    assert list(_plain(sections[3, 2])) == raw
    # the edited sections were not parsed from the file
    assert (0, 3, 1) not in a._section_cache
    assert (0, 3, 2) not in a._section_cache
    assert (0, 3, 4) in a._section_cache
    keys = [k for k in b[0].sections() if k[0] == 3 and k != (3, 3)]
    assert list(sections) == keys
    for key in keys[2:]:
        assert _equal(sections[key], b[0][key])
    assert batch_calls["batched"] == 1


@needs_cpp
def test_added_and_inserted_sections():
    parser = EndfParserCpp()
    a = EndfFile(CU, parser=parser)
    b = EndfFile(CU, parser=parser)
    added = b[0][3, 1].detach()
    added["MT"] = 5
    a[0][3, 5] = added
    sections = a[0].get_sections(3)
    assert _equal(sections[3, 5], added)
    assert list(sections) == [k for k in a[0].sections() if k[0] == 3]
    # a material with its ordered sequence of sections
    c = EndfFile(CU, parser=parser)
    inserted = b[0][3, 1].detach()
    inserted["MT"] = 6
    c[0].insert_section(inserted)
    assert c._materials[0].sequence is not None
    sections = c[0].get_sections(3)
    assert _equal(sections[3, 6], inserted)
    for key in sections:
        if key != (3, 6):
            assert _equal(sections[key], b[0][key])
            assert (0, *key) in c._section_cache


@needs_cpp
def test_appended_material():
    parser = EndfParserCpp()
    a = EndfFile(CU, parser=parser)
    material = a[0].to_tape_dict()
    view = a.append_material(material, mat=2925)
    sections = view.get_sections(3)
    assert list(sections) == [k for k in a[0].sections() if k[0] == 3]
    for key, section in sections.items():
        # the raw lines of the section, as to_tape_dict gives them
        assert isinstance(section, _FrozenSequence)
        assert _equal(section, view[key])
        assert list(_plain(section)) == material[key[0]][key[1]]


# --------------------------------------------------------------------------
# selections
# --------------------------------------------------------------------------


@needs_cpp
@pytest.mark.parametrize(
    "include",
    [
        None,
        3,
        (3,),
        [3],
        (3, 1),  # MF=3 and MF=1, as for parsefile
        [(3, 1), (3, 2)],
        [[3, 1]],
        [3, (1, 451)],
        [(1, 451), 3, (3, 1), 3],
        (6, 12, 14, 15),
        [],
        (),
        [99],
        [0],
    ],
    ids=repr,
)
def test_selections(include):
    a, b = _open_pair(CU, lambda: EndfParserCpp())
    _compare_files(a, b, include, "mark")
    sections = a[0].get_sections(include)
    assert list(sections) == _selected(b[0], include)
    if include in ([], (), [99], [0]):
        assert sections == {}


@needs_cpp
def test_selection_like_parsefile_include():
    parser = EndfParserCpp()
    a = EndfFile(CU, parser=parser)
    for include in [3, [3, (1, 451)], (3, 1)]:
        ordinary = parser.parsefile(str(CU), include=include)
        expected = [
            (mf, mt)
            for mf in ordinary
            for mt in ordinary[mf]
            if mf != 0 and isinstance(ordinary[mf][mt], dict)
        ]
        assert sorted(a[0].get_sections(include)) == sorted(expected)


@needs_cpp
def test_missing_section_raises_key_error():
    a = EndfFile(CU, parser=EndfParserCpp())
    with pytest.raises(KeyError, match="MF=3/MT=999"):
        a[0].get_sections([3, (3, 999)])
    with pytest.raises(KeyError, match="MF=3/MT=999, MF=40/MT=5"):
        a[0].get_sections([(3, 999), (40, 5)])
    with pytest.raises(KeyError):
        a[0][3, 999]
    # nothing was parsed
    assert len(a._section_cache) == 0
    # a deleted section is missing
    del a[0][3, 1]
    with pytest.raises(KeyError, match="MF=3/MT=1"):
        a[0].get_sections([(3, 1)])


@needs_cpp
@pytest.mark.parametrize(
    "include, error",
    [
        ("3", TypeError),
        ([(3, 1, 2)], ValueError),
        ([(3, "a")], TypeError),
        ([3.0], TypeError),
        ({3: 1}, TypeError),
    ],
)
def test_invalid_selections(include, error):
    parser = EndfParserCpp()
    a = EndfFile(CU, parser=parser)
    with pytest.raises(error) as batched:
        a[0].get_sections(include)
    with pytest.raises(error) as ordinary:
        parser.parse(open(TESTDATA / "dec-094_Pu_244.endf").read(), include=include)
    assert str(batched.value) == str(ordinary.value)


@pytest.mark.parametrize("kind", ["python", pytest.param("cpp", marks=needs_cpp)])
def test_repeated_sections_are_ambiguous(kind):
    path = TESTDATA / "gendf" / "am241_nuclide_production.gendf"
    a = EndfFile(path, parser=_parser(kind, endf_format="gendf"))
    keys = a[0].sections()
    assert keys.count((3, 102)) == 3
    with pytest.raises(AmbiguousSectionError) as batched:
        a[0].get_sections(3)
    with pytest.raises(AmbiguousSectionError) as single:
        a[0][3, 102]
    assert str(batched.value) == str(single.value)
    with pytest.raises(AmbiguousSectionError):
        a[0].get_sections([(3, 102)])
    with pytest.raises(AmbiguousSectionError):
        a[0].get_sections()
    # nothing was parsed
    assert len(a._section_cache) == 0
    # the sections with a label of their own
    other = [k for k in keys if keys.count(k) == 1]
    sections = a[0].get_sections(sorted({k[0] for k in other} - {3}))
    assert list(sections) == [k for k in other if k[0] != 3]


@needs_cpp
def test_deleted_material_and_invalidated_file(tmp_path):
    path = tmp_path / "cu.endf"
    shutil.copyfile(CU, path)
    a = EndfFile(path, parser=EndfParserCpp())
    view = a[0]
    del a[0]
    with pytest.raises(RuntimeError):
        view.get_sections(3)
    b = EndfFile(path, parser=EndfParserCpp())
    material = b[0]
    b.export(path, overwrite=True)
    with pytest.raises(StaleSourceError):
        material.get_sections(3)
