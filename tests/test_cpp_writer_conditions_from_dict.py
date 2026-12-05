############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2026/12/05
# Last modified:   2026/12/05
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""The conditions of lookahead statements evaluated with the dictionary
when writing.

When writing, EndfParserPy evaluates the condition of
``if ... [lookahead=n]`` with the dictionary: a variable missing from it
makes a comparison false. EndfParserCpp
does the same, without a lookahead: the value of a variable is that of
its C++ variable if it has been assigned, otherwise that in the
dictionary. Each case is written by both parsers, which must give the
same lines, or both fail. The condition of ``while ... [lookahead=n]``
is evaluated in the same way before each iteration. The recipes are
those of MF1, MF3, MF11 and MF12 of the test flavor (endf_recipes/test).
"""

import pytest
from endf_parserpy import EndfParserCpp, EndfParserPy
from endf_parserpy.compiler.code_generator_writing import generate_cpp_writefun
from endf_parserpy.endf_recipes.test import endf_recipe_dictionary


PARSER_CLASSES = [EndfParserPy, EndfParserCpp]


def _make_parser(ParserCls, **kwargs):
    if ParserCls is EndfParserPy:
        # elements of arrays in the dictionary that are not written, e.g.
        # those of a branch not taken, are no error, as for EndfParserCpp,
        # which has no check_arrays
        kwargs["check_arrays"] = False
    return ParserCls(
        endf_format="test",
        ignore_send_records=True,
        ignore_missing_tpid=True,
        **kwargs,
    )


def _lines(written):
    return written.splitlines() if isinstance(written, str) else list(written)


def _section_dict(mf, mt, **variables):
    return {mf: {mt: {"MAT": 1, "MF": mf, "MT": mt, **variables}}}


def _write_outcome(ParserCls, endf_dict, **kwargs):
    # the lines written, or None if writing fails
    try:
        return _lines(_make_parser(ParserCls, **kwargs).write(endf_dict))
    except Exception:
        return None


def _list_form(value):
    # an array in the list form (array_type list or numpy)
    if isinstance(value, dict):
        return [_list_form(value[k]) for k in sorted(value)]
    return value


def _num_records(lines, mf, mt):
    return len([line for line in lines if line[70:75] == f"{mf:2d}{mt:3d}"])


# MF, MT, variables of the section, number of lines of the section
# written (None: writing fails)
CASES = {
    # an integral float for an integer variable of the condition is
    # accepted as in a field, with the value of the integer
    "int_array_integral_float": (
        3,
        5,
        {"ZA": 1.0, "AWR": 2.0, "N": 1, "X": {1: 2.0}},
        2,
    ),
    "int_array_integral_float_zero": (
        3,
        5,
        {"ZA": 1.0, "AWR": 2.0, "N": 1, "X": {1: 0.0}},
        1,
    ),
    "int_scalar_integral_float": (
        1,
        4,
        {"NX": 3.0, "X": {1: 1.0, 2: 2.0, 3: 3.0}},
        3,
    ),
    "int_scalar_integral_float_else": (1, 4, {"NX": 2.0, "Y": {1: 1.0, 2: 2.0}}, 3),
    # another float is an error, as in a field (EndfParserCpp skipped the
    # branch, with the error of the conversion caught in its lookahead)
    "int_scalar_non_integral_float": (
        1,
        4,
        {"NX": 2.5, "X": {1: 1.0, 2: 2.0}, "Y": {1: 1.0, 2: 2.0}},
        None,
    ),
    "int_array_non_integral_float": (
        3,
        5,
        {"ZA": 1.0, "AWR": 2.0, "N": 1, "X": {1: 2.5}},
        None,
    ),
    # a float for a float variable given as an integer
    "float_scalar_given_as_int": (3, 9, {"ZA": 1.0, "AWR": 2.0, "Y": 3}, 2),
    # a constant on the left of the relation
    "constant_left_missing": (3, 3, {"Y": {1: 1.0, 2: 2.0}}, 3),
    "constant_left_true": (3, 3, {"NX": 1, "X": {1: 1.0}}, 3),
    "constant_left_false": (3, 3, {"NX": 2, "Y": {1: 1.0, 2: 2.0}}, 3),
    # a variable read before the statement only if S > 0 and in the
    # branch beyond the record unit of the lookahead: from the
    # dictionary if not read before (EndfParserCpp read the branch
    # ahead for one unit and left B unread, so that it skipped it)
    "read_before": (3, 12, {"S": 1, "A": 7, "B": 5}, 4),
    "from_dictionary": (3, 12, {"S": 0, "A": 7, "B": 5}, 3),
    "from_dictionary_false": (3, 12, {"S": 0, "A": 7, "B": -5}, 1),
    "missing": (3, 12, {"S": 0, "A": 7}, 1),
    # the index of the element is a variable read in the branch, taken
    # from the dictionary
    "index_from_dictionary": (3, 13, {"N": 2, "X": {1: -1.0, 2: 3.0}}, 3),
    "index_from_dictionary_false": (3, 13, {"N": 2, "X": {1: 1.0, 2: -3.0}}, 1),
    "index_missing": (3, 13, {"X": {1: 1.0, 2: 3.0}}, 1),
    "element_of_index_missing": (3, 13, {"N": 3, "X": {1: 1.0, 2: 3.0}}, 1),
    # an element of an array beyond the n units (MF11/MT2: W[2], with
    # lookahead=1) and a variable after a loop (MF11/MT3: T, lookahead=4)
    "element_beyond_units": (11, 2, {"N": 2, "W": {1: 3, 2: 7}}, 3),
    "element_beyond_units_missing": (11, 2, {"N": 2, "W": {1: 3}}, None),
    "after_loop": (
        11,
        3,
        {"N": 3, "X": {1: 1, 2: 2, 3: 3}, "Z": {1: 4, 2: 5, 3: 6}, "T": 1},
        8,
    ),
    "after_loop_missing": (
        11,
        3,
        {"N": 1, "P": {1: 1}, "Q": {1: 2}, "R": 3},
        4,
    ),
    # while loops (MF12): the condition is evaluated before each
    # iteration with the current value of the loop variable
    "while_integral_float": (12, 1, {"X": {1: 1.5, 2: 2.5}, "L": {1: 4.0, 2: 2}}, 3),
    "while_integral_float_ends": (
        12,
        1,
        {"X": {1: 1.5, 2: 2.5}, "L": {1: 4, 2: 0.0}},
        2,
    ),
    "while_non_integral_float": (12, 1, {"X": {1: 1.5}, "L": {1: 2.5}}, None),
    # S is read before the loop only if F > 0: otherwise from the
    # dictionary (EndfParserCpp raised the error of a missing variable)
    "while_scalar_read_before": (12, 6, {"F": 1, "S": 0, "L": {1: 1, 2: 2}}, 4),
    "while_scalar_from_dictionary": (12, 6, {"F": 0, "S": 0, "L": {1: 1, 2: 2}}, 3),
    "while_scalar_from_dictionary_ends": (
        12,
        6,
        {"F": 0, "S": 1, "L": {1: 2, 2: 1, 3: 5}},
        2,
    ),
    "while_scalar_missing": (12, 6, {"F": 0, "L": {1: 1}}, None),
    # Y[k,2] is beyond the units of the lookahead (lookahead=3, a for
    # loop): its element is missing for k=3
    "while_element_after_loop": (
        12,
        7,
        {"N": {1: 2, 2: 1}, "Y": {1: {1: 1, 2: 5}, 2: {1: 4}}},
        4,
    ),
    # a repeat loop in the branch, an if clause within its records
    "repeat_loop": (11, 1, {"K": {1: 5, 2: 6}, "L": {1: 0, 2: 1}}, 3),
    "if_clause_in_records": (
        11,
        9,
        {"N": 2, "S": 1, "X": {1: 1, 2: -1}, "Z": {1: 4}, "T": 2},
        6,
    ),
}


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
@pytest.mark.parametrize("case", CASES.keys())
def test_write(ParserCls, case):
    mf, mt, variables, num_records = CASES[case]
    lines = _write_outcome(ParserCls, _section_dict(mf, mt, **variables))
    if num_records is None:
        assert lines is None
    else:
        assert _num_records(lines, mf, mt) == num_records


@pytest.mark.parametrize("arrays", ["dict", "list", "numpy"])
@pytest.mark.parametrize("case", CASES.keys())
def test_python_and_cpp_parser_write_the_same(case, arrays):
    mf, mt, variables, _ = CASES[case]
    if arrays != "dict":
        variables = {k: _list_form(v) for k, v in variables.items()}
    endf_dict = _section_dict(mf, mt, **variables)
    lines_py = _write_outcome(EndfParserPy, endf_dict, array_type=arrays)
    lines_cpp = _write_outcome(EndfParserCpp, endf_dict, array_type=arrays)
    assert lines_py == lines_cpp


def test_no_lookahead_in_write_functions():
    # the write functions of the recipes of the test flavor with a
    # lookahead statement evaluate the conditions with the dictionary
    num = 0
    for mf, mts in endf_recipe_dictionary.items():
        for mt, recipe in mts.items():
            if "[lookahead=" not in recipe:
                continue
            code = generate_cpp_writefun("f", recipe, mf=mf, mt=mt)
            assert "with lookahead" not in code
            assert "lookahead of the body" not in code
            assert "cpp_la_left" not in code
            assert "with the dictionary" in code
            num += 1
    assert num > 0
