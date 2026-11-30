############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2024/04/12
# Last modified:   2026/11/30
# License:         MIT
# Copyright (c) 2024 International Atomic Energy Agency (IAEA)
#
############################################################

"""The counter of the records of ``if ... [lookahead=n]`` in the C++
generator.

``lookahead=n`` means the first n record units read at run time: a
HEAD, CONT, DIR, TEXT, INTG, SEND or STOP record counts 1, a LIST,
TAB1 or TAB2 record counts 2 (header and body), as in EndfParserPy.

The records of a lookahead are counted in the recipe text, at code
generation, up to the first record loop or if clause within them: the
code generated for them is cut off after the n-th unit. Neither the
number of iterations of a loop nor the branch of an if clause is known
then, so from there on the rest of the lookahead is counted at run
time (:func:`start_runtime_counting`): the variable ``cpp_la_left``
holds the units left, and the code of each unit begins with a check
that ends the lookahead once they are used up
(:func:`count_lookahead_unit`). The check throws a
``std::out_of_range``, which the catch clause of the lookahead catches
(see ``get_lookahead_catch_clause`` in mode_management.py) and which
leaves loops of any depth. The code of a lookahead without a record
loop or if clause within its records is the same as with counting in
the recipe text only.

The lookahead of ``while [k=start] condition [lookahead=n]`` reads the
body before each iteration in the same way. In addition, a record of
another section (its MAT, MF or MT number differs from those of the
section, e.g. the SEND record) ends it when reading
(:func:`ends_at_control_records`), so that the loop ends there.

When writing, EndfParserPy evaluates the condition with the whole
dictionary. The C++ writer emulates the lookahead with the data of the
dictionary; from its first record loop or if clause on, it has no limit
of units (the mode registers ``register_lookahead_without_unit_limit``):
no counter and no checks are generated, and the records are read until
the end of the lookahead or a missing value ends it.
"""

from . import cpp_primitives as cpp
from .variable_management import find_parent_dict
from .mode_management import lookahead_without_unit_limit


# the C++ variable with the units left of a lookahead counted at run time
RUNTIME_COUNTER = "cpp_la_left"


def init_lookahead_counter(steps, vardict):
    pardic = find_parent_dict("__lookahead", vardict)
    if pardic is not None:
        raise TypeError("already in lookahead")
    vardict["__lookahead"] = steps


def remove_lookahead_counter(vardict):
    if "__lookahead" not in vardict:
        raise TypeError("call at end of lookahead")
    # fewer units than n are left if the records of the lookahead have
    # fewer units, and any number if they are counted at run time
    if vardict["__lookahead"] < 0:
        raise IndexError("implementation error of lookahead")
    del vardict["__lookahead"]
    vardict.pop("__lookahead_runtime", None)
    vardict.pop("__lookahead_control", None)


def end_at_control_records(vardict):
    """Let a record of another section end the current lookahead (that of
    a while loop), see :func:`ends_at_control_records`."""
    pardic = find_parent_dict("__lookahead", vardict, fail=True)
    pardic["__lookahead_control"] = True


def ends_at_control_records(vardict):
    """Whether a record of another section ends the current lookahead:
    the code reading a line then compares its MAT, MF and MT numbers with
    those of the section and ends the lookahead if they differ."""
    pardic = find_parent_dict("__lookahead", vardict)
    return pardic is not None and "__lookahead_control" in pardic


def start_runtime_counting(vardict):
    """Count the rest of the records of the current lookahead at run time,
    from a record loop or an if clause on (no effect if already so). The
    units left are those counted in the recipe text so far."""
    pardic = find_parent_dict("__lookahead", vardict, fail=True)
    if "__lookahead_runtime" not in pardic:
        pardic["__lookahead_runtime"] = pardic["__lookahead"]


def counts_at_runtime(vardict):
    pardic = find_parent_dict("__lookahead", vardict)
    return pardic is not None and "__lookahead_runtime" in pardic


def runtime_counter_definition(vardict):
    """The definition of the counter of a lookahead counted at run time,
    with the units left at its first record loop or if clause, for the
    beginning of the code of its records; empty otherwise."""
    if not counts_at_runtime(vardict) or lookahead_without_unit_limit(vardict):
        return ""
    pardic = find_parent_dict("__lookahead", vardict)
    code = cpp.comment(
        "record units of the lookahead left at its first record loop "
        "or if clause, counted at run time from there"
    )
    code += cpp.statement(f"int {RUNTIME_COUNTER} = {pardic['__lookahead_runtime']}")
    return code


def lookahead_end(vardict):
    """The code that ends a lookahead counted at run time, for a statement
    after its records (see :func:`count_lookahead_unit`)."""
    return cpp.statement(
        'throw std::out_of_range("record units of the lookahead used up")'
    )


def lookahead_end_check(vardict):
    """The code that ends a lookahead counted at run time if its units are
    used up; empty otherwise (also without a limit of units)."""
    if not counts_at_runtime(vardict) or lookahead_without_unit_limit(vardict):
        return ""
    return cpp.pureif(
        f"{RUNTIME_COUNTER} == 0",
        cpp.statement(
            'throw std::out_of_range("record units of the lookahead used up")'
        ),
    )


def count_lookahead_unit(vardict):
    """Count one record unit of the current lookahead, if any.

    Counted in the recipe text, the counter is decreased and no code is
    returned (:func:`should_proceed` tells whether the unit is within the
    lookahead). Counted at run time, the code that ends the lookahead if
    its units are used up and counts the unit otherwise is returned.
    """
    pardic = find_parent_dict("__lookahead", vardict)
    if pardic is None:
        return ""
    if "__lookahead_runtime" in pardic:
        if lookahead_without_unit_limit(vardict):
            return ""
        code = lookahead_end_check(vardict)
        code += cpp.statement(f"{RUNTIME_COUNTER}--")
        return code
    pardic["__lookahead"] -= 1
    return ""


def in_lookahead(vardict):
    return find_parent_dict("__lookahead", vardict) is not None


def should_proceed(vardict):
    pardic = find_parent_dict("__lookahead", vardict)
    return (
        pardic is None or "__lookahead_runtime" in pardic or pardic["__lookahead"] > 0
    )
