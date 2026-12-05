############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2026/11/30
# Last modified:   2026/12/05
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""The loop ``while [k=start] condition [lookahead=n]: ... endwhile``.

Before each iteration, the records of the body are read ahead for the
current value of the loop variable (the first n record units) and the
condition is evaluated with them; when writing, it is evaluated with the
dictionary. The loop ends when the condition is false or an element of
an array assigned in the body is missing (e.g. at the SEND record, or
in the dictionary); any other missing variable of the condition is an
error.

The recipes are MF12/MT1 to MF12/MT11 of the test flavor
(endf_recipes/test/endf_recipe_mf12.py). Each case is read and written
by both parsers, which must give the same result, with the array types
dict, list and numpy. The cases of MT8 to MT11 and the last case of MT7
have lookaheads that end part-way through the body; what they assigned
must not survive them.
"""

import faulthandler
import pytest
from endf_parserpy import EndfParserCpp, EndfParserPy
from endf_parserpy.endf_recipes.test import endf_recipe_mf12
from endf_parserpy.interpreter.custom_exceptions import WhileConditionError
from endf_parserpy.utils.debugging_utils import compare_objects


PARSER_CLASSES = [EndfParserPy, EndfParserCpp]
ARRAY_TYPES = ["dict", "list", "numpy"]

MAT = 1
MF = 12
RECIPES = {
    MF: {
        mt: getattr(endf_recipe_mf12, f"ENDF_RECIPE_MF12_MT{mt}") for mt in range(1, 7)
    }
}


@pytest.fixture(autouse=True)
def _guard_against_endless_loops():
    # a wrong while loop may not end; the process is ended after this time,
    # also within the C++ code
    faulthandler.dump_traceback_later(120, exit=True)
    yield
    faulthandler.cancel_dump_traceback_later()


def _make_parser(ParserCls, **kwargs):
    return ParserCls(
        endf_format="test",
        ignore_send_records=True,
        ignore_missing_tpid=True,
        **kwargs,
    )


def _lines(written):
    return written.splitlines() if isinstance(written, str) else list(written)


def _field(value):
    if isinstance(value, float):
        mantissa, exponent = f"{value:.6e}".split("e")
        return f"{mantissa}{int(exponent):+d}".rjust(11)
    return str(value).rjust(11)


def _line(mt, fields, num):
    fields = list(fields) + [""] * (6 - len(fields))
    text = "".join(_field(v) if v != "" else " " * 11 for v in fields)
    return f"{text}{MAT:4d}{MF:2d}{mt:3d}{num:5d}"


def _section_lines(mt, records):
    """The lines of section MF12/``mt`` with the records ``records``: a
    tuple of six fields for a HEAD or CONT record, ``("LIST", C1, C2,
    L1, L2, N2, values)`` for a LIST record (N1 is the number of
    values), without the SEND record."""
    lines = []
    for rec in records:
        if rec[0] == "LIST":
            c1, c2, l1, l2, n2, values = rec[1:]
            lines.append(_line(mt, (c1, c2, l1, l2, len(values), n2), len(lines) + 1))
            for k in range(0, len(values), 6):
                lines.append(_line(mt, values[k : k + 6], len(lines) + 1))
        else:
            lines.append(_line(mt, rec, len(lines) + 1))
    return lines


def _section(mt, records):
    lines = _section_lines(mt, records)
    send = _line(mt, (0.0, 0.0, 0, 0, 0, 0), 99999)
    lines.append(send.replace(f"{mt:3d}99999", "  099999"))
    return "\n".join(lines)


def _head(*fields):
    return (0.0, 0.0) + tuple(fields) + (0,) * (4 - len(fields))


def _cont(value, flag=0):
    return (0.0, 0.0, value, flag, 0, 0)


def _array(values, start=1):
    return {start + i: v for i, v in enumerate(values)}


# MF12/MT2: NL=1, NZ=2; a production record k (IGA[k] == 0) and a
# matrix record i (IGB[i] > 0) with NG[i] groups
def _prod(k):
    return ("LIST", 300.0, 0.0, 2, 0, 10 + k, [1.0 * k, 2.0 * k, 3.0 * k, 4.0 * k])


def _matrix(i, ng):
    return ("LIST", 300.0, 0.0, ng, i, 20 + i, [0.5 * i + g for g in range(2 * ng)])


def _mt2(num_prod, groups):
    records = [(1.0, 2.0, 1, 2, 0, 0)]
    records += [_prod(k) for k in range(1, num_prod + 1)]
    records += [_matrix(i, ng) for i, ng in enumerate(groups, start=1)]
    section = {"ZA": 1.0, "AWR": 2.0, "NL": 1, "NZ": 2}
    if num_prod + len(groups) > 0:
        section["TEMP"] = 300.0
    if num_prod > 0:
        ks = range(1, num_prod + 1)
        section["IGA"] = {k: 0 for k in ks}
        section["IGP"] = {k: 10 + k for k in ks}
        section["FA"] = {k: {1: {1: 1.0 * k}, 2: {1: 2.0 * k}} for k in ks}
        section["PA"] = {k: {1: {1: 3.0 * k}, 2: {1: 4.0 * k}} for k in ks}
    if groups:
        idx = range(1, len(groups) + 1)
        section["NG"] = {i: groups[i - 1] for i in idx}
        section["IGB"] = {i: i for i in idx}
        section["IG"] = {i: 20 + i for i in idx}
        section["M"] = {
            i: {
                g: {z: {1: 0.5 * i + 2 * (g - 1) + (z - 1)} for z in (1, 2)}
                for g in range(1, groups[i - 1] + 1)
            }
            for i in idx
        }
    return 2, records, section


# MF12/MT9: a run of LIST records k with FA[k,iz,il] and M[k,ig,iz,il],
# NG[k] groups each, then two records that the last lookahead reads as
# the header and the first line of a body of KC values (KC > 6): it ends
# at the SEND record within FA (NL*NZ > 6) or within M
def _mt9(nl, nz, groups, ka):
    def fa(k, iz, il):
        return 100.0 * k + 10 * iz + il

    def m(k, ig, iz, il):
        return 1000.0 * k + 100 * ig + 10 * iz + il

    records = [_head(nl, nz)]
    section = {"NL": nl, "NZ": nz}
    zs, ls = range(1, nz + 1), range(1, nl + 1)
    for k, ng in enumerate(groups, start=1):
        gs = range(1, ng + 1)
        values = [fa(k, iz, il) for iz in zs for il in ls]
        values += [m(k, ig, iz, il) for ig in gs for iz in zs for il in ls]
        records.append(("LIST", 0.0, 0.0, ng, k, 0, values))
        section.setdefault("NG", {})[k] = ng
        section.setdefault("IGB", {})[k] = k
        section.setdefault("FA", {})[k] = {
            iz: {il: fa(k, iz, il) for il in ls} for iz in zs
        }
        section.setdefault("M", {})[k] = {
            ig: {iz: {il: m(k, ig, iz, il) for il in ls} for iz in zs} for ig in gs
        }
    kc = nl * nz * (ka + 1)
    records.append((0.0, 0.0, ka, 0, kc, 0))
    records.append((1.5, 2.5, 3, 4, 5, 6))
    section.update({"KA": ka, "KB": 0, "KC": kc, "KD": 0})
    section.update({"C1": 1.5, "C2": 2.5, "C3": 3, "C4": 4, "C5": 5, "C6": 6})
    return 9, records, section


# recipe MT, records, the expected section (without MAT, MF and MT)
CASES = {
    # CONT records until the SEND record
    "zero_iterations": (1, [_head()], {}),
    "one_iteration": (
        1,
        [_head(), (0.0, 1.5, 4, 0, 0, 0)],
        {"X": {1: 1.5}, "L": {1: 4}},
    ),
    "several_iterations": (
        1,
        [_head()] + [(0.0, 0.5 * k, k, 0, 0, 0) for k in (1, 2, 3)],
        {"X": _array([0.5, 1.0, 1.5]), "L": _array([1, 2, 3])},
    ),
    # two runs of LIST records, the first ends at a record of the second
    "two_runs": _mt2(2, [1, 2, 1]),
    "two_runs_without_first": _mt2(0, [2]),
    "two_runs_without_second": _mt2(3, []),
    "two_runs_empty": _mt2(0, []),
    "two_runs_one_each": _mt2(1, [1]),
    # a body of two records, lookahead=2, k from 0, two records after
    # the loop: the loop ends at a false condition of the first or the
    # second record
    "two_records_first_false": (
        3,
        [_head(), _cont(1), _cont(2), _cont(0), _cont(4)],
        {"A": {0: 1}, "B": {0: 2}, "Z": 0, "Y": 4},
    ),
    "two_records_second_false": (
        3,
        [_head(), _cont(1), _cont(2), _cont(3), _cont(4), _cont(3), _cont(7)],
        {"A": {0: 1, 1: 3}, "B": {0: 2, 1: 4}, "Z": 3, "Y": 7},
    ),
    "two_records_zero_iterations": (
        3,
        [_head(), _cont(0), _cont(1)],
        {"Z": 0, "Y": 1},
    ),
    # a for loop in the body, a while loop in a for loop; the element of
    # the index of the for loop is created before the while loop (empty
    # if it has no iterations), as before a for loop
    "inner_for_loop": (
        4,
        [_head(0, 0, 2), _cont(2), _cont(5), _cont(6), _cont(1), _cont(7)]
        + [_cont(-1), _cont(-1)],
        {
            "N": 2,
            "NP": {1: {1: 2, 2: 1}, 2: {}},
            "Y": {1: {1: {1: 5, 2: 6}, 2: {1: 7}}, 2: {}},
        },
    ),
    "inner_for_loop_second_run": (
        4,
        [_head(0, 0, 2), _cont(-1), _cont(1), _cont(4), _cont(-1)],
        {"N": 2, "NP": {1: {}, 2: {1: 1}}, "Y": {1: {}, 2: {1: {1: 4}}}},
    ),
    "inner_for_loop_gap": (
        4,
        [_head(0, 0, 3), _cont(1), _cont(4), _cont(-1), _cont(-1)]
        + [_cont(2), _cont(5), _cont(6), _cont(-1)],
        {
            "N": 3,
            "NP": {1: {1: 1}, 2: {}, 3: {1: 2}},
            "Y": {1: {1: {1: 4}}, 2: {}, 3: {1: {1: 5, 2: 6}}},
        },
    ),
    # a while loop after the records of a lookahead, an if clause in the
    # body
    "after_if_lookahead": (
        5,
        [_head(), _cont(1), _cont(1, 0), _cont(2, 1), _cont(8), _cont(3, 2), _cont(9)],
        {
            "F": 1,
            "L": {1: 1, 2: 2, 3: 3},
            "W": {1: 0, 2: 1, 3: 2},
            "V": {2: 8, 3: 9},
        },
    ),
    "after_if_lookahead_without_branch": (5, [_head()], {}),
    "after_if_lookahead_zero_iterations": (5, [_head(), _cont(1)], {"F": 1}),
    # the scalar of the condition is read before the loop
    "scalar_read_before": (
        6,
        [_head(1), _cont(0), _cont(1), _cont(2)],
        {"F": 1, "S": 0, "L": {1: 1, 2: 2}},
    ),
    # a for loop within the records of the lookahead (lookahead=3): the
    # loop stops once they are used up, the condition needs Y[k,2]
    "loop_within_lookahead_records": (
        7,
        [_head(), _cont(3), _cont(1), _cont(5), _cont(7), _cont(2), _cont(4), _cont(6)],
        {"N": {1: 3, 2: 2}, "Y": {1: {1: 1, 2: 5, 3: 7}, 2: {1: 4, 2: 6}}},
    ),
    "loop_within_lookahead_records_one_iteration": (
        7,
        [_head(), _cont(2), _cont(1), _cont(5)],
        {"N": {1: 2}, "Y": {1: {1: 1, 2: 5}}},
    ),
    # the lookaheads end part-way through the for loop (the units are
    # used up) and the loop continues
    "loop_within_lookahead_records_partial": (
        7,
        [_head(), _cont(4), _cont(1), _cont(2), _cont(3), _cont(4)]
        + [_cont(3), _cont(5), _cont(6), _cont(7), _cont(2), _cont(8), _cont(9)],
        {
            "N": {1: 4, 2: 3, 3: 2},
            "Y": {1: _array([1, 2, 3, 4]), 2: _array([5, 6, 7]), 3: {1: 8, 2: 9}},
        },
    ),
    # the last lookahead reads the record after the loop as the first of
    # the body and ends at the SEND record
    "lookahead_ends_after_first_record": (
        8,
        [_head(), _cont(1), _cont(2), _cont(3), _cont(4), _cont(5)],
        {"A": {1: 1, 2: 3}, "B": {1: 2, 2: 4}, "Z": 5},
    ),
    "lookahead_ends_after_first_record_zero_iterations": (
        8,
        [_head(), _cont(5)],
        {"Z": 5},
    ),
    # the last lookahead ends within the block M or the list FA
    "lookahead_ends_within_block": _mt9(2, 1, [1, 2], 3),
    # (NG = 0 in the header that the lookahead reads, so that the body
    # ends with the SEND record, which EndfParserPy reads as values: it
    # compares the MAT, MF and MT numbers only of the first line of a
    # record)
    "lookahead_ends_within_list": _mt9(4, 2, [1], 0),
    "lookahead_ends_within_block_zero_iterations": _mt9(2, 1, [], 3),
    # a while loop in a for loop, Z prepared for j before the while loop;
    # the last lookahead ends at the SEND record after the first record
    "prepared_before_loop": (
        10,
        [_head(0, 0, 2), _cont(1), _cont(5), _cont(2), _cont(6), _cont(-1)]
        + [_cont(3), _cont(7), _cont(-1)],
        {"N": 2, "L": {1: {1: 1, 2: 2}, 2: {1: 3}}, "Z": {1: {1: 5, 2: 6}, 2: {1: 7}}},
    ),
    "prepared_before_loop_zero_iterations": (
        10,
        [_head(0, 0, 2), _cont(-1), _cont(3), _cont(7), _cont(-1)],
        {"N": 2, "L": {1: {}, 2: {1: 3}}, "Z": {1: {}, 2: {1: 7}}},
    ),
    # the body uses L[k-1]; the lookaheads end part-way through the for
    # loop, and the last one at the SEND record
    "element_of_previous_iteration": (
        11,
        [
            _head(2),
            _cont(3),
            _cont(5),
            _cont(6),
            _cont(1),
            _cont(7),
            _cont(8),
            _cont(9),
        ],
        {"L": {1: 2, 2: 3, 3: 1}, "Y": {2: {1: 5, 2: 6}, 3: {1: 7, 2: 8, 3: 9}}},
    ),
}


def _expected(mt, section):
    return {MF: {mt: {"MAT": MAT, "MF": MF, "MT": mt, **section}}}


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
@pytest.mark.parametrize("case", CASES.keys())
def test_read(ParserCls, case):
    mt, records, section = CASES[case]
    endf_dict = _make_parser(ParserCls).parse(_section(mt, records))
    compare_objects(endf_dict, _expected(mt, section))


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
@pytest.mark.parametrize("case", CASES.keys())
def test_write(ParserCls, case):
    mt, records, section = CASES[case]
    lines = _lines(_make_parser(ParserCls).write(_expected(mt, section)))
    section_lines = [line for line in lines if line[70:75] == f"{MF:2d}{mt:3d}"]
    assert section_lines == _section_lines(mt, records)


# Both parsers write an array of array_type list or numpy with the index
# of its first access as the first index of each level, which here is the
# second element of a row, Y[k,2], in the condition: writing then fails
# (EndfParserPy: UnavailableIndexError, EndfParserCpp: IndexError), as
# with if ... [lookahead=n]
_LIST_FIRST_ACCESS = {
    "loop_within_lookahead_records",
    "loop_within_lookahead_records_one_iteration",
    "loop_within_lookahead_records_partial",
}
ROUND_TRIPS = [
    (ParserCls, arrays, case)
    for case in CASES
    for ParserCls in PARSER_CLASSES
    for arrays in ARRAY_TYPES
    if not (arrays != "dict" and case in _LIST_FIRST_ACCESS)
]


@pytest.mark.parametrize("ParserCls, arrays, case", ROUND_TRIPS)
def test_round_trip(ParserCls, arrays, case):
    mt, records, _ = CASES[case]
    text = _section(mt, records)
    parser = _make_parser(ParserCls, array_type=arrays)
    endf_dict = parser.parse(text)
    lines = _lines(parser.write(endf_dict))
    assert lines[: len(records) + _num_body_lines(records)] == text.splitlines()[:-1]
    compare_objects(parser.parse("\n".join(lines)), endf_dict)


def _num_body_lines(records):
    return sum((len(r[6]) + 5) // 6 for r in records if r[0] == "LIST")


@pytest.mark.parametrize("arrays", ARRAY_TYPES)
@pytest.mark.parametrize("case", CASES.keys())
def test_python_and_cpp_parser_read_the_same(arrays, case):
    mt, records, _ = CASES[case]
    text = _section(mt, records)
    dict_py = _make_parser(EndfParserPy, array_type=arrays).parse(text)
    dict_cpp = _make_parser(EndfParserCpp, array_type=arrays).parse(text)
    compare_objects(dict_py, dict_cpp)


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
@pytest.mark.parametrize("arrays", ["list", "numpy"])
@pytest.mark.parametrize("case", sorted(_LIST_FIRST_ACCESS))
def test_first_access_in_condition_with_list_arrays(ParserCls, arrays, case):
    mt, records, _ = CASES[case]
    endf_dict = _make_parser(EndfParserPy, array_type=arrays).parse(
        _section(mt, records)
    )
    with pytest.raises(Exception, match="index"):
        _make_parser(ParserCls, array_type=arrays).write(endf_dict)


@pytest.mark.parametrize("case", CASES.keys())
def test_python_and_cpp_parser_write_the_same(case):
    mt, _, section = CASES[case]
    endf_dict = _expected(mt, section)
    lines_py = _lines(_make_parser(EndfParserPy).write(endf_dict))
    lines_cpp = _lines(_make_parser(EndfParserCpp).write(endf_dict))
    assert lines_py == lines_cpp


@pytest.mark.parametrize("arrays", ["list", "numpy"])
@pytest.mark.parametrize(
    "case", [case for case in CASES if case not in _LIST_FIRST_ACCESS]
)
def test_python_and_cpp_parser_write_the_same_list_arrays(case, arrays):
    mt, records, _ = CASES[case]
    endf_dict = _make_parser(EndfParserPy, array_type=arrays).parse(
        _section(mt, records)
    )
    lines_py = _lines(_make_parser(EndfParserPy, array_type=arrays).write(endf_dict))
    lines_cpp = _lines(_make_parser(EndfParserCpp, array_type=arrays).write(endf_dict))
    assert lines_py == lines_cpp


def test_body_read_ahead_once_per_iteration():
    # MF12/MT1 with three iterations: the body is read ahead four times
    # (the fourth reaches the SEND record) and executed three times
    calls = []

    class CountingParser(EndfParserPy):
        def run_instruction(self, tree):
            if tree.data == "while_body":
                calls.append("__lookahead" in self.loop_vars)
            return super().run_instruction(tree)

    records = [_head()] + [_cont(k) for k in (1, 2, 3)]
    _make_parser(CountingParser).parse(_section(1, records))
    assert calls == [True, False] * 3 + [True]


# a missing variable of the condition that is not an element of an array
# assigned in the body: MF12/MT6 with F=0, S is not read
STATEMENT = "`while [k=1] L[k] > S [lookahead=1]:` (line 6)"
MESSAGE = (
    f"recipe of MF=12/MT=6: the variable S in the condition of the while "
    f"statement {STATEMENT} is missing; only an element of an array assigned "
    "in the body of the loop may be missing, which ends the loop"
)


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
@pytest.mark.parametrize("num", [0, 1])
def test_missing_scalar_when_reading(ParserCls, num):
    records = [_head(0)] + [_cont(k) for k in range(1, num + 1)]
    with pytest.raises(Exception) as excinfo:
        _make_parser(ParserCls).parse(_section(6, records))
    assert MESSAGE in str(excinfo.value)
    if ParserCls is EndfParserPy:
        assert isinstance(excinfo.value, WhileConditionError)


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
def test_missing_scalar_when_writing(ParserCls):
    endf_dict = _expected(6, {"F": 0, "L": {1: 1}})
    with pytest.raises(Exception) as excinfo:
        _make_parser(ParserCls).write(endf_dict)
    assert MESSAGE in str(excinfo.value)


def test_messages_the_same_in_both_parsers():
    text = _section(6, [_head(0), _cont(1)])
    messages = []
    for ParserCls in PARSER_CLASSES:
        with pytest.raises(Exception) as excinfo:
            _make_parser(ParserCls).parse(text)
        messages.append(str(excinfo.value))
    # the parsers add their record log or the section to the message
    assert all(MESSAGE in m for m in messages)


def test_missing_array_of_condition():
    # an element of an array that the body does not assign is an error,
    # also when the condition is false otherwise
    recipe = RECIPES[MF][1].replace("L[k] > 0 [", "L[k] > 0 and Q[1] > 0 [")
    recipe = recipe.replace(
        "[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD",
        "[MAT,MF,MT/ 0.0, 0.0, 0, 0, N, 0] HEAD\n"
        "for i=1 to N:\n"
        "    [MAT,MF,MT/ 0.0, 0.0, Q[i], 0, 0, 0] CONT\n"
        "endfor",
    )
    parser = EndfParserPy(
        recipes={MF: {1: recipe}}, ignore_missing_tpid=True, ignore_send_records=True
    )
    with pytest.raises(WhileConditionError, match="the variable Q in the condition"):
        parser.parse(_section(1, [_head(0, 0, 0)]))
    endf_dict = parser.parse(_section(1, [_head(0, 0, 1), _cont(2), _cont(4)]))
    compare_objects(endf_dict[MF][1]["L"], {1: 4})


def test_surplus_element_with_check_arrays():
    # IGA[3] == 5 ends the first run of MF12/MT2, so FA[3], PA[3] and
    # IGP[3] are not accessed: check_arrays reports them
    _, records, section = _mt2(2, [1])
    section["IGA"][3] = 5
    section["IGP"][3] = 13
    section["FA"][3] = {1: {1: 1.0}, 2: {1: 1.0}}
    section["PA"][3] = {1: {1: 1.0}, 2: {1: 1.0}}
    endf_dict = _expected(2, section)
    with pytest.raises(IndexError):
        _make_parser(EndfParserPy, check_arrays=True).write(endf_dict)
    lines = _lines(_make_parser(EndfParserPy, check_arrays=False).write(endf_dict))
    assert lines[: _num_records(records)] == _section_lines(2, records)
    # EndfParserCpp has no check_arrays: it writes the run up to the end
    # of the loop without an error (a known limitation, see the guide)
    lines_cpp = _lines(_make_parser(EndfParserCpp).write(endf_dict))
    assert lines_cpp == lines


def _num_records(records):
    return len(records) + _num_body_lines(records)
