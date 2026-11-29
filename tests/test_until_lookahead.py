############################################################
#
# Author(s):       Daniel L. Aldama
# Email:           dlopezaldama@gmail.com
# Creation date:   2026/11/29
# Last modified:   2026/11/29
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""Tests of `until <condition> [lookahead=n]` in the recipe language.

A section holds first a block of records of kind A (L1 = 0), then a block
of records of kind B (L1 > 0); the number of records of each kind is not
given. The loop over the A records ends when the next record is not of
kind A (read ahead) or after the last record of the section, so that each
kind gets its own counter from 1 (as the production records and the
matrix records of the GENDF flavor). The C++ code generator is tested
with the recipes of the gendf flavor (tests/test_gendf_flavor.py).
"""

import pytest

from endf_parserpy import EndfParserPy
from endf_parserpy.endf_recipes import get_recipe_dict
from endf_parserpy.recipe_parser import get_recipe_parser


RECIPE = """
[MAT, 3, MT/ ZA, AWR, 0, 0, 0, NLAST] HEAD
if KA[1] == 0 [lookahead=1]:
    repeat [k=1]:
        [MAT, 3, MT/ 0.0, 0.0, KA[k], 0, 1, IDA[k]/ A[k]] LIST
    until IDA[k] == NLAST or KA[k+1] != 0 [lookahead=1]
endif
if KB[1] > 0 [lookahead=1]:
    repeat [i=1]:
        [MAT, 3, MT/ 0.0, 0.0, KB[i], 0, 1, IDB[i]/ B[i]] LIST
    until IDB[i] == NLAST
endif
SEND
"""


def _parser(**opts):
    recipes = {0: get_recipe_dict("endf6")[0], 3: RECIPE}
    return EndfParserPy(recipes=recipes, **opts)


def _fmt(x):
    return f"{x:11.4E}".replace("E", "")[:11].rjust(11)


def _line(fields, mt, ns):
    return "".join(fields).ljust(66) + f" 125 3{mt:3d}{ns:5d}"


def _tape(records, nlast, mt=1):
    """records: list of (kind, id, value)."""
    lines = [" tape".ljust(66) + "   1 0  0    0"]
    ns = 1
    head = [" 1.001000+3", " 9.991700-1"] + [f"{0:11d}"] * 3 + [f"{nlast:11d}"]
    lines.append(_line(head, mt, ns))
    for kind, ident, value in records:
        ns += 1
        fields = [" 0.000000+0", " 0.000000+0", f"{kind:11d}", f"{0:11d}"]
        fields += [f"{1:11d}", f"{ident:11d}"]
        lines.append(_line(fields, mt, ns))
        ns += 1
        lines.append(_line([f"{value:11.6f}"], mt, ns))
    lines.append(" " * 66 + " 125 3  099999")
    lines.append(" " * 66 + " 125 0  0    0")
    lines.append(" " * 66 + "   0 0  0    0")
    lines.append(" " * 66 + "  -1 0  0    0")
    return "\n".join(lines) + "\n"


def _section_lines(lines, mt=1):
    if isinstance(lines, str):
        lines = lines.split("\n")
    return [line[:75] for line in lines if line[70:75] == f" 3{mt:3d}"]


def test_grammar_accepts_until_lookahead():
    tree = get_recipe_parser().parse(RECIPE)
    tails = [t for t in tree.iter_subtrees() if t.data == "repeat_tail"]
    assert len(tails) == 2
    assert any(
        any(getattr(c, "data", None) == "lookahead_option" for c in t.children)
        for t in tails
    )


@pytest.mark.parametrize(
    "records, expected",
    [
        (
            [(0, 1, 1.0), (0, 2, 2.0), (1, 3, 3.0), (1, 4, 4.0)],
            {"IDA": {1: 1, 2: 2}, "IDB": {1: 3, 2: 4}},
        ),
        ([(0, 1, 1.0), (0, 2, 2.0), (0, 4, 4.0)], {"IDA": {1: 1, 2: 2, 3: 4}}),
        ([(2, 1, 1.0), (2, 4, 4.0)], {"IDB": {1: 1, 2: 4}}),
        ([(0, 4, 4.0)], {"IDA": {1: 4}}),
    ],
    ids=["A-then-B", "only-A", "only-B", "one-A"],
)
def test_two_counters(records, expected):
    text = _tape(records, nlast=4)
    parser = _parser()
    sec = parser.parse(text)[3][1]
    for key in ("IDA", "IDB"):
        assert sec.get(key) == expected.get(key)
    if "IDA" in expected:
        assert sec["A"] == {k: float(i) for k, i in expected["IDA"].items()}
    if "IDB" in expected:
        assert sec["B"] == {k: float(i) for k, i in expected["IDB"].items()}
    # written back: the same records
    written = _parser(preserve_value_strings=True).write(
        _parser(preserve_value_strings=True).parse(text)
    )
    assert _section_lines(written) == _section_lines(text)


def test_missing_variable_ends_the_loop_when_writing():
    # writing: the loop over the A records ends at the last element of the
    # dictionary (KA[k+1] missing), not with an error, and the B records
    # follow
    text = _tape([(0, 1, 1.0), (0, 2, 2.0), (1, 4, 4.0)], nlast=4)
    parser = _parser(preserve_value_strings=True)
    endf_dict = parser.parse(text)
    sec = endf_dict[3][1]
    assert sec["KA"] == {1: 0, 2: 0} and sec["KB"] == {1: 1}
    assert _section_lines(parser.write(endf_dict)) == _section_lines(text)
