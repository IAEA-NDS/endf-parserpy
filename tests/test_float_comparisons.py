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

"""Float variables compared in if-conditions with all relations.

The C++ class of float values (EndfFloatCpp) had ==, != and < only, so
that the code generated for a condition such as ``X > 0.5`` or
``0.5 < X`` with a float variable X did not compile (ambiguous
conversion). The recipes MF3/MT10 and MF3/MT11 of the test flavor
(endf_recipes/test/endf_recipe_mf3.py) compare float variables with all
relations, also with the number on the left and in the condition of a
lookahead; both parsers must read and write the same.
"""

import pytest
from endf_parserpy import EndfParserCpp, EndfParserPy
from endf_parserpy.utils.debugging_utils import compare_objects


PARSER_CLASSES = [EndfParserPy, EndfParserCpp]


def _make_parser(ParserCls):
    return ParserCls(
        endf_format="test", ignore_send_records=True, ignore_missing_tpid=True
    )


def _lines(written):
    return written.splitlines() if isinstance(written, str) else list(written)


def _section(mt, **variables):
    return {3: {mt: {"MAT": 1, "MF": 3, "MT": mt, **variables}}}


# recipe MT, the variables of the section (the branch shows in the name
# of the variable of the CONT record)
CASES = {
    "eq_number_left": (10, {"X": 7.0, "Y": 9.0, "H": 1}),
    "gt": (10, {"X": 3.0, "Y": 1.0, "A": 1}),
    "ge_equal": (10, {"X": 2.0, "Y": 2.0, "B": 1}),
    "lt_number_left": (10, {"X": 1.0, "Y": 5.0, "C": 1}),
    "le": (10, {"X": -2.0, "Y": 0.0, "D": 1}),
    "le_equal": (10, {"X": -1.0, "Y": 0.0, "D": 1}),
    "ge_le_ne_number_left": (10, {"X": -0.25, "Y": 0.0, "E": 1}),
    "else": (10, {"X": 0.25, "Y": 1.0, "G": 1}),
    "lookahead_gt_true": (11, {"Z": 1.0}),
    "lookahead_gt_false": (11, {"W": 0.25}),
}


@pytest.mark.parametrize("ParserCls", PARSER_CLASSES)
@pytest.mark.parametrize("case", CASES.keys())
def test_write_and_read_branch(ParserCls, case):
    mt, variables = CASES[case]
    endf_dict = _section(mt, **variables)
    parser = _make_parser(ParserCls)
    lines = _lines(parser.write(endf_dict))
    compare_objects(parser.parse("\n".join(lines)), endf_dict)


@pytest.mark.parametrize("case", CASES.keys())
def test_python_and_cpp_parser_agree(case):
    mt, variables = CASES[case]
    endf_dict = _section(mt, **variables)
    lines_py = _lines(_make_parser(EndfParserPy).write(endf_dict))
    lines_cpp = _lines(_make_parser(EndfParserCpp).write(endf_dict))
    assert lines_py == lines_cpp
    text = "\n".join(lines_py)
    compare_objects(
        _make_parser(EndfParserPy).parse(text), _make_parser(EndfParserCpp).parse(text)
    )
