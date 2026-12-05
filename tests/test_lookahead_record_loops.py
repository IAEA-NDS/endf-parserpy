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

"""Record loops within the records of ``if ... [lookahead=n]``.

``lookahead=n`` means the first n record units read at run time: a HEAD,
CONT, DIR, TEXT or INTG record counts 1, a LIST, TAB1 or TAB2 record
counts 2 (header and body). A ``for`` or ``repeat`` loop within these
records stops once they are used up; the until condition of a
``repeat`` loop is then not evaluated, as its variables may not have
been read.

The recipes MF11/MT1 to MF11/MT11 of the test flavor
(endf_recipes/test/endf_recipe_mf11.py) have an else branch that reads
the same records under other names, so that the branch chosen can be
seen in the dictionary. Each case is read by both parsers, which must
give the same dictionary, and the dictionary is written by both
parsers, which must give the same lines. EndfParserCpp counted the
records of a lookahead in the recipe text, so that a loop among them
read all its iterations.
"""

import pytest
from endf_parserpy import EndfParserCpp, EndfParserPy
from endf_parserpy.utils.debugging_utils import compare_objects


PARSER_CLASSES = [EndfParserPy, EndfParserCpp]

MAT = 1
MF = 11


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


def _section(mt, records):
    """The lines of section MF11/``mt`` with the records ``records``: a
    tuple of six fields for a HEAD or CONT record, ``("LIST", C1, C2,
    L1, L2, values)`` for a LIST record (N1 is the number of values)."""
    lines = []
    for rec in records:
        if rec[0] == "LIST":
            c1, c2, l1, l2, values = rec[1:]
            lines.append(_line(mt, (c1, c2, l1, l2, len(values), 0), len(lines) + 1))
            for k in range(0, len(values), 6):
                lines.append(_line(mt, values[k : k + 6], len(lines) + 1))
        else:
            lines.append(_line(mt, rec, len(lines) + 1))
    lines.append(
        _line(mt, (0.0, 0.0, 0, 0, 0, 0), 99999).replace(f"{mt:3d}99999", "  099999")
    )
    return "\n".join(lines)


def _head(n=0):
    return (0.0, 0.0, 0, 0, n, 0)


def _cont(value, flag=0):
    return (0.0, 0.0, value, flag, 0, 0)


# recipe MT, records, the variables of the section that is read (they
# show the branch chosen)
CASES = {
    # repeat loop, lookahead=1: the until condition needs L[2] and L[3]
    "A_repeat_until": (
        1,
        [
            _head(),
            (0.0, 0.0, 5, 0, 0, 0),
            (0.0, 0.0, 6, 0, 0, 0),
            (0.0, 0.0, 7, 1, 0, 0),
        ],
        {"K", "L"},
    ),
    # for loop, lookahead=1: W[2] is not read, the condition is false
    "B_for_condition_beyond": (2, [_head(2), _cont(3), _cont(7)], {"N", "V"}),
    # for loop of two records, lookahead=4
    "for_zero_iterations": (3, [_head(0), _cont(5)], {"N", "T"}),
    "for_record_after_loop_read": (
        3,
        [_head(1), _cont(1), _cont(2), _cont(5)],
        {"N", "X", "Z", "T"},
    ),
    "for_used_up_at_loop_end": (
        3,
        [_head(2), _cont(1), _cont(2), _cont(3), _cont(4), _cont(5)],
        {"N", "P", "Q", "R"},
    ),
    "for_used_up_within_loop": (
        3,
        [_head(3)] + [_cont(k) for k in range(1, 7)] + [_cont(5)],
        {"N", "P", "Q", "R"},
    ),
    # lookahead=3
    "for_used_up_within_iteration_one_iteration": (
        4,
        [_head(1), _cont(1), _cont(2), _cont(5)],
        {"N", "X", "Z", "T"},
    ),
    "for_used_up_within_iteration": (
        4,
        [_head(2), _cont(1), _cont(2), _cont(3), _cont(4), _cont(5)],
        {"N", "P", "Q", "R"},
    ),
    # for loop of a LIST record, lookahead=3
    "for_list_zero_iterations": (5, [_head(0), _cont(5)], {"N", "T"}),
    "for_list_one_iteration": (
        5,
        [_head(1), ("LIST", 0.0, 0.0, 0, 0, [1.0, 2.0]), _cont(5)],
        {"N", "NX", "X", "T"},
    ),
    "for_list_used_up_between_header_and_body": (
        5,
        [
            _head(2),
            ("LIST", 0.0, 0.0, 0, 0, [1.0, 2.0]),
            ("LIST", 0.0, 0.0, 0, 0, [3.0]),
            _cont(5),
        ],
        {"N", "NP", "P", "R"},
    ),
    # repeat loop of two records, lookahead=4
    "repeat_record_after_loop_read": (
        6,
        [_head(), _cont(1, 1), _cont(2), _cont(5)],
        {"X", "E", "Z", "T"},
    ),
    "repeat_used_up_at_loop_end": (
        6,
        [_head(), _cont(1, 0), _cont(2), _cont(3, 1), _cont(4), _cont(5)],
        {"P", "F", "Q", "R"},
    ),
    "repeat_used_up_within_loop": (
        6,
        [_head(), _cont(1, 0), _cont(2), _cont(3, 0), _cont(4)]
        + [_cont(5, 1), _cont(6), _cont(5)],
        {"P", "F", "Q", "R"},
    ),
    # lookahead=3
    "repeat_used_up_within_iteration_one_iteration": (
        7,
        [_head(), _cont(1, 1), _cont(2), _cont(5)],
        {"X", "E", "Z", "T"},
    ),
    "repeat_used_up_within_iteration": (
        7,
        [_head(), _cont(1, 0), _cont(2), _cont(3, 0), _cont(4)]
        + [_cont(5, 1), _cont(6), _cont(5)],
        {"P", "F", "Q", "R"},
    ),
    # repeat loop of a LIST record, lookahead=3
    "repeat_list_one_iteration": (
        8,
        [_head(), ("LIST", 0.0, 0.0, 1, 0, [1.0, 2.0]), _cont(5)],
        {"E", "NX", "X", "T"},
    ),
    "repeat_list_used_up_between_header_and_body": (
        8,
        [
            _head(),
            ("LIST", 0.0, 0.0, 0, 0, [1.0, 2.0]),
            ("LIST", 0.0, 0.0, 1, 0, [3.0]),
            _cont(5),
        ],
        {"F", "NP", "P", "R"},
    ),
    # for loop within an if clause, an if clause within the loop,
    # lookahead=5
    "if_loop_if_one_inner_branch": (
        9,
        [_head(2), _cont(1), _cont(1), _cont(2), _cont(-1), _cont(5)],
        {"N", "S", "X", "Z", "T"},
    ),
    "if_loop_if_two_inner_branches": (
        9,
        [_head(2), _cont(1), _cont(1), _cont(2), _cont(1), _cont(3), _cont(5)],
        {"N", "S", "P", "Q", "R"},
    ),
    "if_loop_if_no_inner_branch": (
        9,
        [_head(2), _cont(1), _cont(-1), _cont(-2), _cont(5)],
        {"N", "S", "X", "T"},
    ),
    "if_loop_if_no_loop": (9, [_head(2), _cont(-1), _cont(5)], {"N", "S", "T"}),
    # a lookahead after the records of another lookahead
    "lookahead_after_lookahead_if": (10, [_head(), _cont(1), _cont(2)], {"A", "B"}),
    "lookahead_after_lookahead_else": (
        10,
        [_head(), _cont(1), _cont(-2)],
        {"A", "C"},
    ),
    "lookahead_after_lookahead_outer_else": (
        10,
        [_head(), _cont(-1), _cont(2)],
        {"D", "G"},
    ),
    # a lookahead after an if clause whose branches use up the records
    # of another lookahead
    "lookahead_after_if_clause_if": (
        11,
        [_head(), _cont(2), _cont(3), _cont(4)],
        {"A", "X", "B"},
    ),
    "lookahead_after_if_clause_else": (
        11,
        [_head(), _cont(1), _cont(3), _cont(-4)],
        {"A", "Y", "C"},
    ),
    "lookahead_after_if_clause_outer_else": (
        11,
        [_head(), _cont(-1), _cont(3), _cont(4)],
        {"D", "G", "H"},
    ),
}


def _variables(section):
    return {k for k in section if k not in ("MAT", "MF", "MT")}


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
@pytest.mark.parametrize("case", CASES.keys())
def test_read_branch(ParserCls, case):
    mt, records, variables = CASES[case]
    endf_dict = _make_parser(ParserCls).parse(_section(mt, records))
    assert _variables(endf_dict[MF][mt]) == variables


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
@pytest.mark.parametrize("case", CASES.keys())
def test_write_round_trip(ParserCls, case):
    mt, records, _ = CASES[case]
    text = _section(mt, records)
    endf_dict = _make_parser(ParserCls).parse(text)
    lines = _lines(_make_parser(ParserCls).write(endf_dict))
    section_lines = [line for line in lines if line[70:75] == f"{MF:2d}{mt:3d}"]
    assert section_lines == text.splitlines()[:-1]
    compare_objects(_make_parser(ParserCls).parse("\n".join(lines)), endf_dict)


@pytest.mark.parametrize("case", CASES.keys())
def test_python_and_cpp_parser_read_the_same(case):
    mt, records, _ = CASES[case]
    text = _section(mt, records)
    dict_py = _make_parser(EndfParserPy).parse(text)
    dict_cpp = _make_parser(EndfParserCpp).parse(text)
    compare_objects(dict_py, dict_cpp)


def _write_outcome(parser, endf_dict):
    # the lines written, or None if writing fails
    try:
        return _lines(parser.write(endf_dict))
    except Exception:
        return None


@pytest.mark.parametrize("arrays", ["dict", "list", "numpy"])
@pytest.mark.parametrize("case", CASES.keys())
def test_python_and_cpp_parser_write_the_same(case, arrays):
    # with array_type list or numpy, both parsers would fail to write a
    # dictionary of MF11/MT2 with W, whose condition uses W[2] before
    # W[1] is written (see test_while_loop.py)
    mt, records, _ = CASES[case]
    endf_dict = _make_parser(EndfParserPy, array_type=arrays).parse(
        _section(mt, records)
    )
    lines_py = _write_outcome(_make_parser(EndfParserPy, array_type=arrays), endf_dict)
    lines_cpp = _write_outcome(
        _make_parser(EndfParserCpp, array_type=arrays), endf_dict
    )
    assert lines_py == lines_cpp


def test_for_loop_stops_iterating_in_lookahead():
    # MF11/MT3 with N=50: the lookahead of four units ends in the second
    # iteration, the loop of the else branch then reads all 50
    records = [_head(50)] + [_cont(k) for k in range(1, 101)] + [_cont(5)]
    calls = []

    class CountingParser(EndfParserPy):
        def run_instruction(self, tree):
            if tree.data == "for_body":
                calls.append("__lookahead" in self.loop_vars)
            return super().run_instruction(tree)

    endf_dict = _make_parser(CountingParser).parse(_section(3, records))
    assert _variables(endf_dict[MF][3]) == {"N", "P", "Q", "R"}
    assert calls.count(True) == 2
    assert calls.count(False) == 50


def test_condition_beyond_the_lookahead_records_when_writing():
    # The condition of a lookahead may only use variables read within its
    # n units: MF11/MT2 (lookahead=1) uses W[2], read by the second
    # record, so that it is false when reading. When writing, both
    # parsers evaluate the condition with the dictionary, so it is true
    # for this dictionary and both write the if branch.
    endf_dict = {MF: {2: {"MAT": MAT, "MF": MF, "MT": 2, "N": 2, "W": {1: 3, 2: 7}}}}
    lines_py = _lines(_make_parser(EndfParserPy).write(endf_dict))
    lines_cpp = _lines(_make_parser(EndfParserCpp).write(endf_dict))
    assert lines_py == lines_cpp
    assert len([line for line in lines_py if line[70:75] == f"{MF:2d}  2"]) == 3
