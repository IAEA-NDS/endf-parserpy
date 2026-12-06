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

"""The static checks of ``while [k=start] condition [lookahead=n]``.

Both parsers apply them when the recipes are prepared, with the same
message (``utils/while_loops.py``): EndfParserPy when it is created, the
C++ generator for each recipe before any code is generated. The rule
against nested lookaheads (``utils/lookahead_records.py``) applies to the
lookahead of a while loop as to that of an if statement.
"""

import pytest
from endf_parserpy import EndfParserPy
from endf_parserpy.compiler.endf2cpp import generate_cpp_module_code
from endf_parserpy.endf_recipes import get_recipe_dict
from endf_parserpy.interpreter.endf_recipe_utils import get_recipe_parsetree_dic
from endf_parserpy.utils.lookahead_records import NestedLookaheadError
from endf_parserpy.utils.while_loops import (
    WhileLoopError,
    check_recipe_dict_while_loops,
)


def _recipe(statements):
    lines = ["[MAT, 3, MT/ ZA, AWR, 0, 0, N, 0] HEAD"]
    lines += statements
    lines += ["SEND"]
    return "\n" + "\n".join(lines) + "\n"


def _indent(lines):
    return ["    " + line for line in lines]


CONT_LM = "[MAT, 3, MT/ 0.0, 0.0, L[k], M[k], 0, 0] CONT"
CONT_A = "[MAT, 3, MT/ 0.0, 0.0, A, 0, 0, 0] CONT"


def _while(cond, body=(CONT_LM,), var="k", start="1", lookahead=1):
    return (
        [f"while [{var}={start}] {cond} [lookahead={lookahead}]:"]
        + _indent(body)
        + ["endwhile"]
    )


LOOP_Y = ["for i=1 to N:", "    [MAT, 3, MT/ 0.0, 0.0, Y[i], 0, 0, 0] CONT", "endfor"]

# recipe and the expected error: None if accepted, otherwise the class
# and the line of the while (or inner lookahead) statement and a part of
# the message
CASES = {
    "accepted": (_recipe(_while("L[k] == 0")), None),
    "accepted_with_scalar": (_recipe(_while("L[k] == 0 and N > 0")), None),
    "accepted_two_indices": (
        _recipe(
            ["for j=1 to N:"]
            + _indent(
                _while("L[k,j] > 0", ["[MAT, 3, MT/ 0.0, 0.0, L[k,j], 0, 0, 0] CONT"])
            )
            + ["endfor"]
        ),
        None,
    ),
    "accepted_other_arrays": (
        _recipe(LOOP_Y + _while("Y[1] > 0 and L[k] != Y[N] or k > 3")),
        None,
    ),
    "accepted_start_expression": (_recipe(_while("L[k] == 0", start="N+1")), None),
    "accepted_scalar_in_body": (
        _recipe(
            _while(
                "L[k] == 0 and B > 0",
                [CONT_LM, "[MAT, 3, MT/ 0.0, 0.0, B, 0, 0, 0] CONT"],
                lookahead=2,
            )
        ),
        None,
    ),
    "accepted_scalar_before_in_branch": (
        _recipe(["if N > 0:", "    " + CONT_A, "endif"] + _while("L[k] < A")),
        None,
    ),
    "no_body_element": (
        _recipe(_while("N > 0")),
        (WhileLoopError, 3, "uses no element of an array assigned in the body"),
    ),
    "array_not_of_body": (
        _recipe(LOOP_Y + _while("Y[k] > 0")),
        (WhileLoopError, 6, "uses no element of an array assigned in the body"),
    ),
    "constant_index": (
        _recipe(_while("L[1] == 0")),
        (WhileLoopError, 3, "uses no element of an array assigned in the body"),
    ),
    "array_of_named_list_body": (
        _recipe(
            _while(
                "X[k] > 0",
                ["[MAT, 3, MT/ 0.0, 0.0, 0, 0, 1, 0/ X[k] ] LIST (sec[k])"],
                lookahead=2,
            )
        ),
        (WhileLoopError, 3, "uses no element of an array assigned in the body"),
    ),
    "index_k_plus_1": (
        _recipe(_while("L[k] == 0 and L[k+1] == 0")),
        (WhileLoopError, 3, "uses the loop variable k in the index k+1 of L[k+1]"),
    ),
    "index_k_minus_1": (
        _recipe(_while("L[k-1] == 0 or L[k] == 0")),
        (WhileLoopError, 3, "uses the loop variable k in the index k-1 of L[k-1]"),
    ),
    "index_with_element": (
        _recipe(_while("L[M[k]] == 0 and L[k] > 0")),
        (WhileLoopError, 3, "uses the loop variable k in the index M[k] of L[M[k]]"),
    ),
    "loopvar_of_for": (
        _recipe(["for k=1 to N:"] + _indent(_while("L[k] == 0")) + ["endfor"]),
        (WhileLoopError, 4, "is already the variable of the enclosing loop"),
    ),
    "loopvar_of_while": (
        _recipe(_while("L[k] == 0", [CONT_LM] + _while("L[k] > 1"), lookahead=1)),
        (WhileLoopError, 5, "is already the variable of the enclosing loop"),
    ),
    "misspelled": (
        _recipe(_while("L[k] == 0 and NN > 0")),
        (WhileLoopError, 3, "the variable NN in the condition"),
    ),
    "scalar_only_after_loop": (
        _recipe(_while("L[k] == A") + [CONT_A]),
        (WhileLoopError, 3, "the variable A in the condition"),
    ),
    "scalar_in_section_before": (
        _recipe(["(sec)", CONT_A, "(/sec)"] + _while("L[k] == A")),
        (WhileLoopError, 6, "the variable A in the condition"),
    ),
    # the lookahead of the while loop and the rule against nested ones
    "lookahead_within_body_records": (
        _recipe(
            _while(
                "L[k] == 0",
                ["if A > 0 [lookahead=1]:", "    " + CONT_A, "endif", CONT_LM],
                lookahead=1,
            )
        ),
        (NestedLookaheadError, 4, "is within the records of the lookahead statement"),
    ),
    "lookahead_after_body_records": (
        _recipe(
            _while(
                "L[k] == 0",
                [CONT_LM, "if A > 0 [lookahead=1]:", "    " + CONT_A, "endif"],
                lookahead=1,
            )
        ),
        None,
    ),
    "while_within_if_records": (
        _recipe(
            ["if A > 0 [lookahead=2]:", "    " + CONT_A]
            + _indent(_while("L[k] == 0"))
            + ["endif"]
        ),
        (NestedLookaheadError, 5, "is within the records of the lookahead statement"),
    ),
    "while_after_if_records": (
        _recipe(
            ["if A > 0 [lookahead=1]:", "    " + CONT_A]
            + _indent(_while("L[k] == 0"))
            + ["endif"]
        ),
        None,
    ),
    "while_within_while_records": (
        _recipe(
            _while(
                "L[k] == 0",
                _while(
                    "P[m] > 0", ["[MAT, 3, MT/ 0.0, 0.0, P[m], 0, 0, 0] CONT"], var="m"
                )
                + [CONT_LM],
            )
        ),
        (NestedLookaheadError, 4, "is within the records of the lookahead statement"),
    ),
    "while_after_while_records": (
        _recipe(
            _while(
                "L[k] == 0",
                [CONT_LM]
                + _while(
                    "P[k,m] > 0",
                    ["[MAT, 3, MT/ 0.0, 0.0, P[k,m], 0, 0, 0] CONT"],
                    var="m",
                ),
            )
        ),
        None,
    ),
}


def _python_error(recipe):
    try:
        EndfParserPy(recipes={3: {1: recipe}})
    except (WhileLoopError, NestedLookaheadError) as exc:
        return exc
    return None


def _cpp_error(recipe):
    try:
        generate_cpp_module_code({3: {1: recipe}}, "while_loop_checks_test")
    except (WhileLoopError, NestedLookaheadError) as exc:
        return exc
    return None


def _statement(recipe, line):
    return recipe.splitlines()[line - 1].strip()


@pytest.mark.parametrize("case", CASES.keys())
def test_checks_in_both_parsers(case):
    recipe, expected = CASES[case]
    py_error = _python_error(recipe)
    cpp_error = _cpp_error(recipe)
    if expected is None:
        assert py_error is None
        assert cpp_error is None
        return
    cls, line, part = expected
    assert type(py_error) is cls
    assert type(cpp_error) is cls
    assert str(py_error) == str(cpp_error)
    message = str(py_error)
    assert message.startswith("recipe of MF=3/MT=1: ")
    assert part in message
    assert f"`{_statement(recipe, line)}` (line {line})" in message


def test_message_of_misspelled_variable():
    recipe = _recipe(_while("L[k] == 0 and NN > 0"))
    assert str(_python_error(recipe)) == (
        "recipe of MF=3/MT=1: the variable NN in the condition of the while "
        "statement `while [k=1] L[k] == 0 and NN > 0 [lookahead=1]:` (line 3) "
        "occurs neither in a record before the loop nor in its body"
    )


def test_message_of_missing_body_element():
    recipe = _recipe(_while("N > 0"))
    assert str(_python_error(recipe)) == (
        "recipe of MF=3/MT=1: the condition of the while statement "
        "`while [k=1] N > 0 [lookahead=1]:` (line 3) uses no element of an "
        "array assigned in the body of the loop with the loop variable k as "
        "an index (e.g. X[k]), which ends the loop when it is missing"
    )


def test_message_for_recipe_of_mf():
    recipe = _recipe(_while("N > 0"))
    with pytest.raises(WhileLoopError, match=r"^recipe of MF=3: "):
        EndfParserPy(recipes={3: recipe})


def test_body_arrays_annotated():
    recipe = _recipe(
        _while(
            "L[k] == 0",
            [
                CONT_LM,
                "[MAT, 3, MT/ 0.0, 0.0, 0, 0, NP[k], 0/ {Z[k,i]}{i=1 to NP[k]} ] LIST",
                "[MAT, 3, MT/ 0.0, 0.0, 0, 0, 1, 0/ X[k] ] LIST (sec[k])",
            ],
            lookahead=1,
        )
    )
    tree_dic = get_recipe_parsetree_dic({3: {1: recipe}})
    assert check_recipe_dict_while_loops(tree_dic, {3: {1: recipe}}) == 1
    loop = next(tree_dic[3][1].find_data("while_loop"))
    info = loop._while_loop
    assert info.loopvar == "k"
    # the variables of the body of the named LIST record are in its section
    assert info.body_arrays == {"L", "M", "NP", "Z"}
    assert info.label == "MF=3/MT=1"


def test_while_loops_of_the_shipped_flavors():
    for flavor in ("pendf", "errorr", "gendf"):
        recipes = get_recipe_dict(flavor)
        tree_dic = get_recipe_parsetree_dic(recipes)
        assert check_recipe_dict_while_loops(tree_dic, recipes) == 0
    # endf6-ext, endf6 and jendl: the loops over the prompt fission
    # neutrons and photons of MF6/MT18 with JP > 0
    for flavor in ("endf6-ext", "endf6", "jendl"):
        recipes = get_recipe_dict(flavor)
        tree_dic = get_recipe_parsetree_dic(recipes)
        assert check_recipe_dict_while_loops(tree_dic, recipes) == 2
    # the recipes of MF12 of the test flavor
    recipes = get_recipe_dict("test")
    tree_dic = get_recipe_parsetree_dic(recipes)
    assert check_recipe_dict_while_loops(tree_dic, recipes) == 12
