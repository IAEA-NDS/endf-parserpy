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

"""Regression tests for array elements in if-conditions with lookahead
in write mode.

When writing, EndfParserPy evaluates the condition of
``if ... [lookahead=n]`` with the dictionary, and a comparison involving
a variable missing from the dictionary is false, so the branch is
skipped. The code generated for EndfParserCpp emulates the lookahead and
fills a missing variable with a default value (-99999 or -99999.9). A
scalar filled so does not count as read since 14d8a71, but an array
element did: for a dictionary without the array X, ``X[1] != 0`` and
``X[1] < 0`` were true, and the writer entered the branch and failed
with ``KeyError: 'X'``. A missing element of an existing array was
already handled.

The recipes MF3/MT4 to MF3/MT9 of the test flavor
(endf_recipes/test/endf_recipe_mf3.py) reproduce these cases.
"""

import pytest
from endf_parserpy import EndfParserCpp, EndfParserPy
from endf_parserpy.utils.debugging_utils import compare_objects


PARSER_CLASSES = [EndfParserCpp, EndfParserPy]


def _make_parser(ParserCls):
    return ParserCls(
        endf_format="test", ignore_send_records=True, ignore_missing_tpid=True
    )


def _lines(written):
    return written.splitlines() if isinstance(written, str) else list(written)


def _section_dict(mt, **variables):
    return {3: {mt: {"MAT": 1, "MF": 3, "MT": mt, "ZA": 1.0, "AWR": 2.0, **variables}}}


# recipe MT, variables of the section, number of the records of the branch
# that are written (0: the branch is skipped)
CASES = {
    # X[1] != 0 with a float array (MT4) and an integer array (MT5)
    "ne_float_missing": (4, {"N": 2}, 0),
    "ne_float_missing_no_loop": (4, {"N": 0}, 0),
    "ne_float_element_missing": (4, {"N": 2, "X": {2: 6.0}}, 0),
    "ne_float_false": (4, {"N": 1, "X": {1: 0.0}}, 0),
    "ne_float_true": (4, {"N": 2, "X": {1: 5.0, 2: 6.0}}, 2),
    "ne_int_missing": (5, {"N": 2}, 0),
    "ne_int_missing_no_loop": (5, {"N": 0}, 0),
    "ne_int_element_missing": (5, {"N": 2, "X": {2: 6}}, 0),
    "ne_int_false": (5, {"N": 1, "X": {1: 0}}, 0),
    "ne_int_true": (5, {"N": 2, "X": {1: 5, 2: 6}}, 2),
    # X[1] < 0 with a float array (MT6) and an integer array (MT7)
    "lt_float_missing": (6, {"N": 2}, 0),
    "lt_float_element_missing": (6, {"N": 2, "X": {2: -6.0}}, 0),
    "lt_float_false": (6, {"N": 1, "X": {1: 0.0}}, 0),
    "lt_float_true": (6, {"N": 2, "X": {1: -5.0, 2: 6.0}}, 2),
    "lt_int_missing": (7, {"N": 2}, 0),
    "lt_int_element_missing": (7, {"N": 2, "X": {2: -6}}, 0),
    "lt_int_false": (7, {"N": 1, "X": {1: 0}}, 0),
    "lt_int_true": (7, {"N": 2, "X": {1: -5, 2: 6}}, 2),
    # X[1,1] != 0 with a two-dimensional array (MT8)
    "ne_2d_missing": (8, {"N": 2, "M": 2}, 0),
    "ne_2d_element_missing": (8, {"N": 1, "M": 2, "X": {1: {2: 6.0}}}, 0),
    "ne_2d_false": (8, {"N": 1, "M": 1, "X": {1: {1: 0.0}}}, 0),
    "ne_2d_true": (
        8,
        {"N": 2, "M": 2, "X": {1: {1: 5.0, 2: 6.0}, 2: {1: 7.0, 2: 8.0}}},
        4,
    ),
    # Y != 0 with a scalar (MT9)
    "scalar_missing": (9, {}, 0),
    "scalar_false": (9, {"Y": 0.0}, 0),
    "scalar_true": (9, {"Y": 3.0}, 1),
}


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
@pytest.mark.parametrize("case", CASES.keys())
def test_write_lookahead_condition_with_array_element(ParserCls, case):
    mt, variables, num_records = CASES[case]
    parser = _make_parser(ParserCls)
    endf_dict = _section_dict(mt, **variables)
    lines = _lines(parser.write(endf_dict))
    # the HEAD record and the records of the branch
    section_lines = [line for line in lines if line[70:75] == f" 3{mt:3d}"]
    assert len(section_lines) == num_records + 1
    if num_records > 0:
        compare_objects(parser.parse("\n".join(lines)), endf_dict)


@pytest.mark.parametrize("case", CASES.keys())
def test_python_and_cpp_parser_agree(case):
    mt, variables, _ = CASES[case]
    endf_dict = _section_dict(mt, **variables)
    lines_py = _lines(_make_parser(EndfParserPy).write(endf_dict))
    lines_cpp = _lines(_make_parser(EndfParserCpp).write(endf_dict))
    assert lines_py == lines_cpp
