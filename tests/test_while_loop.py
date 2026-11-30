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

"""The loop ``while [k=start] condition [lookahead=n]: ... endwhile``.

Before each iteration, the records of the body are read ahead for the
current value of the loop variable (the first n record units) and the
condition is evaluated with them; when writing, it is evaluated with the
dictionary. The loop ends when the condition is false or an element of
an array assigned in the body is missing (e.g. at the SEND record, or
in the dictionary); any other missing variable of the condition is an
error.

The recipes are MF12/MT1 to MF12/MT7 of the test flavor
(endf_recipes/test/endf_recipe_mf12.py). Each case is read and written
by both parsers, which must give the same result, with the array types
dict, list and numpy.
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


# EndfParserPy writes an array of array_type list or numpy with the index
# of its first access as the first index of each level, which here is the
# second element of a row, Y[k,2], in the condition: writing then fails
# (UnavailableIndexError), as with if ... [lookahead=n]
_PY_LIST_FIRST_ACCESS = {
    "loop_within_lookahead_records",
    "loop_within_lookahead_records_one_iteration",
}
ROUND_TRIPS = [
    (ParserCls, arrays, case)
    for case in CASES
    for ParserCls in PARSER_CLASSES
    for arrays in ARRAY_TYPES
    if not (
        ParserCls is EndfParserPy and arrays != "dict" and case in _PY_LIST_FIRST_ACCESS
    )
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


@pytest.mark.parametrize("case", CASES.keys())
def test_python_and_cpp_parser_write_the_same(case):
    mt, _, section = CASES[case]
    endf_dict = _expected(mt, section)
    lines_py = _lines(_make_parser(EndfParserPy).write(endf_dict))
    lines_cpp = _lines(_make_parser(EndfParserCpp).write(endf_dict))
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
