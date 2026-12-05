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

"""Tests of the counter of the lookahead records in the C++ generator
(compiler/lookahead_management.py)."""

import pytest
from endf_parserpy.compiler.lookahead_management import (
    init_lookahead_counter,
    remove_lookahead_counter,
    in_lookahead,
)


def test_init_lookahead_counter_in_lookahead_raises():
    # the error was created without being raised, so that a second
    # counter silently replaced the first one
    outer = {}
    init_lookahead_counter(2, outer)
    inner = {"__up": outer}
    with pytest.raises(TypeError, match="already in lookahead"):
        init_lookahead_counter(1, inner)
    with pytest.raises(TypeError, match="already in lookahead"):
        init_lookahead_counter(1, outer)
    assert outer["__lookahead"] == 2
    assert "__lookahead" not in inner


def test_init_and_remove_lookahead_counter():
    vardict = {}
    init_lookahead_counter(1, vardict)
    assert in_lookahead(vardict)
    assert in_lookahead({"__up": vardict})
    vardict["__lookahead"] = 0
    remove_lookahead_counter(vardict)
    assert not in_lookahead(vardict)


def _generated_code(recipe):
    from endf_parserpy.compiler.endf2cpp import generate_cpp_module_code

    return generate_cpp_module_code({3: {1: recipe}}, "lookahead_test")


RECIPE_WITHOUT_LOOP = """
[MAT, 3, MT/ ZA, AWR, 0, 0, 0, 0] HEAD
if NX > 0 [lookahead=2]:
    [MAT, 3, MT/ 0.0, 0.0, NX, 0, 0, 0] CONT
    [MAT, 3, MT/ 0.0, 0.0, 0, 0, NX, 0/ {X[i]}{i=1 to NX} ] LIST
endif
SEND
"""

RECIPE_WITH_LOOP = """
[MAT, 3, MT/ ZA, AWR, 0, 0, N, 0] HEAD
if K > 0 [lookahead=3]:
    [MAT, 3, MT/ 0.0, 0.0, K, 0, 0, 0] CONT
    for i=1 to N:
        [MAT, 3, MT/ 0.0, 0.0, 0, 0, NX[i], 0/ {X[i,j]}{j=1 to NX[i]} ] LIST
    endfor
    [MAT, 3, MT/ 0.0, 0.0, M, 0, 0, 0] CONT
endif
SEND
"""


def test_lookahead_without_loop_counted_in_recipe_text():
    # the records are counted at code generation: the body of the LIST
    # record (the second unit) is the last record read by the lookahead
    code = _generated_code(RECIPE_WITHOUT_LOOP)
    assert "cpp_la_left" not in code


def test_lookahead_with_loop_counted_at_run_time():
    # counted in the recipe text up to the loop (the CONT record), from
    # there at run time: two units are left; the parse function checks
    # the header and the body of the LIST record and the CONT record
    # after the loop, the code of the real reading has no checks; the
    # write function has no lookahead
    code = _generated_code(RECIPE_WITH_LOOP)
    assert code.count("int cpp_la_left = 2;") == 1
    assert code.count("cpp_la_left--;") == 3
    assert code.count("if (cpp_la_left == 0) {") == 3


def test_lookahead_with_fewer_units_than_n():
    # the records of the lookahead have one unit, fewer than n; the
    # generator failed with IndexError("implementation error of lookahead")
    recipe = """
    [MAT, 3, MT/ ZA, AWR, 0, 0, 0, 0] HEAD
    if K > 0 [lookahead=3]:
        [MAT, 3, MT/ 0.0, 0.0, K, 0, 0, 0] CONT
    endif
    SEND
    """
    code = _generated_code(recipe)
    assert "cpp_la_left" not in code


def test_if_clause_within_lookahead_records():
    # an if clause within the records of a lookahead: counted at run time
    # from there, and the if statement without lookahead option evaluates
    # its condition before its body, which is read once (no nested
    # lookahead block)
    recipe = """
    [MAT, 3, MT/ ZA, AWR, 0, 0, 0, 0] HEAD
    if M > 0 [lookahead=3]:
        [MAT, 3, MT/ 0.0, 0.0, K, 0, 0, 0] CONT
        if K > 0:
            [MAT, 3, MT/ 0.0, 0.0, L, 0, 0, 0] CONT
        endif
        [MAT, 3, MT/ 0.0, 0.0, M, 0, 0, 0] CONT
    endif
    SEND
    """
    code = _generated_code(recipe)
    # one lookahead block in the parse function; the write function
    # evaluates the condition with the dictionary
    assert code.count("// if statement evaluation with lookahead") == 1
    assert code.count("// if statement evaluation with the dictionary") == 1
    assert code.count("int cpp_la_left = 2;") == 1
    assert code.count("cpp_la_left--;") == 2
