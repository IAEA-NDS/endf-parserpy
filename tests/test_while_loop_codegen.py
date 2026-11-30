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

"""The code generated for ``while [k=start] condition [lookahead=n]``.

Each iteration of the C++ loop begins with the lookahead of the body,
generated as that of an if statement; when reading, a record of another
section ends it, and its record units are counted as those of an if
statement, at run time from a record loop on (the counter is defined
within the loop, i.e. for each iteration). When writing, it has no limit
of units. The behavior is tested in test_while_loop.py.
"""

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
