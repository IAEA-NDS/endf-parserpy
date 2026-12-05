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

"""The code generated for ``while [k=start] condition [lookahead=n]``.

When reading, each iteration of the C++ loop begins with the lookahead
of the body, generated as that of an if statement; a record of another
section ends it, and its record units are counted as those of an if
statement, at run time from a record loop on (the counter is defined
within the loop, i.e. for each iteration). The lookahead has local
variables only for the variables it assigns: an empty array for an array
of the body whose loop never uses an element of an earlier iteration,
otherwise a copy. When writing, the condition is evaluated with the
dictionary, without a lookahead. The behavior is tested in
test_while_loop.py.
"""

import re
import pytest
from endf_parserpy.recipe_parser import get_recipe_parser
from endf_parserpy.utils.while_loops import check_while_loops

from endf_parserpy.compiler.code_generator_parsing import generate_cpp_parsefun
from endf_parserpy.compiler.code_generator_writing import generate_cpp_writefun
from endf_parserpy.endf_recipes.test import endf_recipe_mf12


CONTROL_CHECK = 'throw std::out_of_range("record of another section in the lookahead")'


def _recipe(mt):
    return getattr(endf_recipe_mf12, f"ENDF_RECIPE_MF12_MT{mt}")


def test_control_records_end_the_lookahead_when_reading():
    parse_code = generate_cpp_parsefun("f", _recipe(1), mf=12, mt=1)
    write_code = generate_cpp_writefun("f", _recipe(1), mf=12, mt=1)
    assert parse_code.count(CONTROL_CHECK) == 1
    assert CONTROL_CHECK not in write_code


@pytest.mark.parametrize("mt", range(1, 12))
def test_no_lookahead_when_writing(mt):
    code = generate_cpp_writefun("f", _recipe(mt), mf=12, mt=mt)
    assert "// lookahead of the body of the while loop" not in code
    assert "try {" not in code
    assert code.count("// the condition of the while loop with the dictionary") == (
        2 if mt == 2 else 1
    )


def test_runtime_counter_defined_in_each_iteration():
    # MF12/MT7: lookahead=3, a for loop after the first record
    code = generate_cpp_parsefun("f", _recipe(7), mf=12, mt=7)
    loop = code.index("for (int var_k_0d_int_Scalar = cpp_to_integer(1);;")
    counter = code.index("int cpp_la_left = 2;")
    assert loop < counter
    assert code.count("int cpp_la_left") == 1
    assert "int cpp_la_left" not in generate_cpp_writefun("f", _recipe(7), mf=12, mt=7)


def test_static_counting_without_loop():
    # MF12/MT2: lookahead=1, the body of the LIST record is not read ahead
    code = generate_cpp_parsefun("f", _recipe(2), mf=12, mt=2)
    assert "cpp_la_left" not in code
    assert code.count(CONTROL_CHECK) == 2


def test_message_of_missing_variable_in_code():
    message = (
        "recipe of MF=12/MT=6: the variable S in the condition of the while "
        "statement `while [k=1] L[k] > S [lookahead=1]:` (line 6) is missing"
    )
    for generate in (generate_cpp_parsefun, generate_cpp_writefun):
        code = generate("f", _recipe(6), mf=12, mt=6)
        assert code.count(message) == 1


def _copied_arrays(code):
    # the arrays copied by a lookahead (as for an if statement)
    return set(re.findall(r"NestedArray<[^>]*>& glob_(var_\w+) = ", code))


def _lookaheads(code):
    # the declarations of the lookahead blocks of the while loops
    return re.findall(
        r"// lookahead of the body of the while loop\n(.*?)try \{", code, re.S
    )


@pytest.mark.parametrize("mt", range(1, 12))
def test_arrays_of_the_body_not_copied(mt):
    # only MT11, whose body uses L[k-1], copies an array
    code = generate_cpp_parsefun("f", _recipe(mt), mf=12, mt=mt)
    expected = {"var_L_1d_int_NestedArray"} if mt == 11 else set()
    assert _copied_arrays(code) == expected


def test_variables_not_assigned_get_no_local_variable():
    # MF12/MT2: the second lookahead declares the arrays of its body,
    # empty, and the scalars it assigns, but not the arrays of the first
    # run (nor MAT, MF, MT, ZA, AWR, the loop variable)
    code = generate_cpp_parsefun("f", _recipe(2), mf=12, mt=2)
    first, second = _lookaheads(code)
    assert "NestedArray<int, 1> var_IGA_1d_int_NestedArray;" in first
    assert "var_IGA_1d_int_NestedArray" not in second
    assert "var_FA_3d_double_NestedArray" not in second
    assert "NestedArray<int, 1> var_IGB_1d_int_NestedArray;" in second
    assert "EndfFloatCpp var_TEMP_0d_double_Scalar = glob_var_TEMP" in first
    for name in ("var_MAT_", "var_ZA_", "var_AWR_", "var_k_", "var_i_"):
        assert name not in first + second


def test_scalar_read_before_not_copied():
    # MF12/MT6: S of the condition is read before the loop
    code = generate_cpp_parsefun("f", _recipe(6), mf=12, mt=6)
    (lookahead,) = _lookaheads(code)
    assert "var_S_" not in lookahead and "aux_S_read" not in lookahead


def test_element_prepared_before_loop_prepared_in_lookahead():
    # MF12/MT10: the element Z[j] is prepared before the while loop (Z is
    # not in the condition); the lookahead prepares it in its own array
    code = generate_cpp_parsefun("f", _recipe(10), mf=12, mt=10)
    prepare = "ptr_Z_2d_idx0 = var_Z_2d_int_NestedArray.prepare(var_j_0d_int_Scalar);"
    loop = code.index("for (int var_k_0d_int_Scalar")
    (lookahead,) = _lookaheads(code)
    assert code.count(prepare) == 2
    assert code.index(prepare) < loop
    assert "NestedArray<int, 2> var_Z_2d_int_NestedArray;" in lookahead
    assert lookahead.index("NestedArray<int, 1>* ptr_Z_2d_idx0;") < lookahead.index(
        prepare
    )


HEAD = "[MAT,MF,MT/ 0.0, 0.0, 0, 0, N, 0] HEAD\n"
LOOP = "while [k=1] L[k] > 0 [lookahead=1]:\n"
CONT = "    [MAT,MF,MT/ 0.0, 0.0, {}, 0, 0, 0] CONT\n"
CURRENT_INDEX_CASES = {
    "current element": (
        HEAD + LOOP + CONT.format("L[k]") + "endwhile\nSEND\n",
        {("L", 1)},
    ),
    "earlier element in a loop bound": (
        HEAD
        + "while [k=2] L[k] > 0 [lookahead=1]:\n"
        + CONT.format("L[k]")
        + "    for i=1 to L[k-1]:\n"
        + CONT.format("Y[k,i]")
        + "    endfor\nendwhile\nSEND\n",
        {("Y", 2)},
    ),
    "constant index": (
        HEAD + LOOP + CONT.format("L[k]") + CONT.format("L[1]") + "endwhile\nSEND\n",
        set(),
    ),
    "read before the loop": (
        HEAD + CONT.format("L[1]") + LOOP + CONT.format("L[k]") + "endwhile\nSEND\n",
        set(),
    ),
    "read after the loop": (
        HEAD
        + LOOP
        + CONT.format("L[k]")
        + "endwhile\n"
        + CONT.format("L[1]")
        + "SEND\n",
        {("L", 1)},
    ),
    "in a for loop with its variable": (
        HEAD
        + "for j=1 to N:\n"
        + "while [k=1] L[j,k] > 0 [lookahead=1]:\n"
        + CONT.format("L[j,k]")
        + CONT.format("M[k,j]")
        + "endwhile\nendfor\nSEND\n",
        {("L", 2)},
    ),
    "in a for loop without its variable": (
        HEAD
        + "for j=1 to N:\n"
        + LOOP
        + CONT.format("L[k]")
        + "endwhile\nendfor\nSEND\n",
        set(),
    ),
    "read after the loop in a for loop": (
        HEAD
        + "for j=1 to N:\n"
        + "while [k=1] L[j,k] > 0 [lookahead=1]:\n"
        + CONT.format("L[j,k]")
        + "endwhile\n"
        + CONT.format("L[j,1]")
        + "endfor\nSEND\n",
        set(),
    ),
    "abbreviation before the loop": (
        "A := L[1]\n"
        + HEAD
        + LOOP
        + CONT.format("L[k]")
        + CONT.format("A")
        + "endwhile\nSEND\n",
        set(),
    ),
    "in a section": (
        HEAD + "(sec)\n" + LOOP + CONT.format("L[k]") + "endwhile\n(/sec)\nSEND\n",
        {("L", 1)},
    ),
}


@pytest.mark.parametrize("case", CURRENT_INDEX_CASES.keys())
def test_current_index_arrays(case):
    recipe, expected = CURRENT_INDEX_CASES[case]
    tree = get_recipe_parser().parse(recipe)
    (info,) = check_while_loops(tree, recipe)
    assert info.current_index_arrays == expected
