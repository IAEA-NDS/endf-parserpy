############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2026/11/30
# Last modified:   2026/12/01
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""The rule against a lookahead within the records of another lookahead.

A lookahead statement must not come before the n record units of
another lookahead are used up, nor after a record loop that begins
within them. Both parsers check this when the recipes are prepared
(``utils/lookahead_records.py``), with the same message. Before,
EndfParserPy raised a ValueError only when reading such a section, and
writing succeeded; the C++ generator raised ``TypeError: nested
lookahead is not possible``; a lookahead after a loop within the
records of another one was accepted by both.
"""

import pytest
from endf_parserpy import EndfParserPy
from endf_parserpy.compiler.endf2cpp import generate_cpp_module_code
from endf_parserpy.endf_recipes import get_recipe_dict
from endf_parserpy.interpreter.endf_recipe_utils import get_recipe_parsetree_dic
from endf_parserpy.utils.lookahead_records import (
    NestedLookaheadError,
    check_recipe_dict_lookahead_nesting,
)


def _recipe(lookahead, statements):
    lines = ["[MAT, 3, MT/ ZA, AWR, 0, 0, N, 0] HEAD"]
    lines.append(f"if A > 0 [lookahead={lookahead}]:")
    lines += ["    " + line for line in statements]
    lines += ["endif", "SEND"]
    return "\n" + "\n".join(lines) + "\n"


INNER = [
    "if B > 0 [lookahead=1]:",
    "    [MAT, 3, MT/ 0.0, 0.0, B, 0, 0, 0] CONT",
    "endif",
]
CONT_A = "[MAT, 3, MT/ 0.0, 0.0, A, 0, 0, 0] CONT"
LIST_X = "[MAT, 3, MT/ 0.0, 0.0, 0, 0, NX, 0/ {X[i]}{i=1 to NX} ] LIST"
LOOP = [
    "for i=1 to N:",
    "    [MAT, 3, MT/ 0.0, 0.0, Y[i], 0, 0, 0] CONT",
    "endfor",
]

# recipe, line of the inner and of the outer lookahead statement if the
# inner one is within the records of the outer one, None otherwise
CASES = {
    # one unit of two left at the inner lookahead
    "within_records": (_recipe(2, [CONT_A] + INNER), (5, 3)),
    # the first statement of the records
    "first_statement": (_recipe(1, INNER + [CONT_A]), (4, 3)),
    # after the records
    "after_records": (_recipe(1, [CONT_A] + INNER), None),
    # a LIST record counts 2
    "after_list": (_recipe(3, [CONT_A, LIST_X] + INNER), None),
    "within_list": (_recipe(4, [CONT_A, LIST_X] + INNER), (6, 3)),
    # after a loop that begins within the records, however many units
    # it may use
    "after_loop": (_recipe(2, LOOP + [CONT_A] + INNER), (8, 3)),
    "within_loop": (_recipe(2, ["for j=1 to N:"] + INNER + ["endfor"]), (5, 3)),
    # a loop after the records
    "loop_after_records": (_recipe(1, [CONT_A] + LOOP + INNER), None),
    # an if clause counts the branch with the fewest units
    "after_if_without_else": (
        _recipe(2, [CONT_A, "if N > 0:", "    " + LIST_X, "endif"] + INNER),
        (8, 3),
    ),
    "after_if_with_else": (
        _recipe(
            2,
            [CONT_A, "if N > 0:", "    " + LIST_X, "else:", "    " + LIST_X, "endif"]
            + INNER,
        ),
        None,
    ),
    # an elif with lookahead option is not within the records
    "elif": (
        _recipe(1, [CONT_A]).replace(
            "endif\nSEND",
            "elif B > 0 [lookahead=1]:\n    [MAT, 3, MT/ 0.0, 0.0, B, 0, 0, 0] CONT\n"
            + "endif\nSEND",
        ),
        None,
    ),
}


def _python_error(recipe):
    try:
        EndfParserPy(recipes={3: {1: recipe}})
    except NestedLookaheadError as exc:
        return str(exc)
    return None


def _cpp_error(recipe):
    try:
        generate_cpp_module_code({3: {1: recipe}}, "nested_lookahead_test")
    except NestedLookaheadError as exc:
        return str(exc)
    return None


def _statement(recipe, line):
    return recipe.splitlines()[line - 1].strip()


@pytest.mark.parametrize("case", CASES.keys())
def test_rule_in_both_parsers(case):
    recipe, lines = CASES[case]
    msg_py = _python_error(recipe)
    msg_cpp = _cpp_error(recipe)
    assert msg_py == msg_cpp
    if lines is None:
        assert msg_py is None
        return
    inner, outer = lines
    assert msg_py == (
        f"recipe of MF=3/MT=1: the lookahead statement "
        f"`{_statement(recipe, inner)}` (line {inner}) is within the records "
        f"of the lookahead statement `{_statement(recipe, outer)}` "
        f"(line {outer}); a lookahead must not come before the n record "
        "units of another lookahead are used up, nor after a record loop "
        "that begins within them"
    )
    assert _statement(recipe, inner).startswith("if B > 0 [lookahead=1]")
    assert _statement(recipe, outer).startswith("if A > 0 [lookahead=")


def test_rule_with_recipe_of_an_mf():
    recipe = CASES["within_records"][0]
    with pytest.raises(NestedLookaheadError, match=r"^recipe of MF=3: "):
        EndfParserPy(recipes={3: recipe})


def test_nested_lookahead_error_is_a_value_error():
    assert issubclass(NestedLookaheadError, ValueError)


@pytest.mark.parametrize(
    "flavor",
    ["endf6-ext", "endf6", "jendl", "pendf", "errorr", "gendf", "gamendf", "test"],
)
def test_rule_accepts_shipped_recipes(flavor):
    recipes = get_recipe_dict(flavor)
    num = check_recipe_dict_lookahead_nesting(
        get_recipe_parsetree_dic(recipes), recipes
    )
    expected = {
        "endf6-ext": 62,
        "endf6": 58,
        "jendl": 61,
        "pendf": 59,
        "errorr": 0,
        # the if statements of MF3, MF6, MF12, MF13, MF16 and MF21-MF26, and
        # the while loops over the production records
        "gendf": 31,
        "gamendf": 0,
        # with the 12 while loops and the if statement of MF12
        "test": 37,
    }
    assert num == expected[flavor]
