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
