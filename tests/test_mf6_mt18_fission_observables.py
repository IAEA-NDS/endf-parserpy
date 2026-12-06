############################################################
#
# Author(s):       Daniel Lopez Aldama
# Email:           dlopezaldama@gmail.com
# Creation date:   2026/12/06
# Last modified:   2026/12/06
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""MF6/MT18 with JP > 0: fission observables (ENDF-102, 6.2 and 6.3.9.3).

The recipe reads the subsections of the prompt fission neutrons and
photons into neutron[nu] and photon[nu], with the header fields in
ZAPN, AWPN, LIPN, LAWN and ZAPG, AWPG, LIPG, LAWG. The tables are pn
and pg (the probabilities P(nu,E)) for a particle with JPX > 0, and yi
(the usual yield) for a particle with JPX = 0 given in the section.
LAW = 0, -5 and -15 have no further records; LAW = 1 and 7 are read
into the section distribution; any other LAW > 0 stops, as does
JP > 0 with MT /= 18. The sections are synthetic, built like those
of U-235, U-238 and Pu-239 of ENDF/B-VIII.1 (JP = 11).
"""

import copy
import pytest
from endf_parserpy import EndfParserCpp, EndfParserPy


_E = [1.0e-5, 2.0e7]


def _law1():
    return {
        "LANG": 1,
        "LEP": 2,
        "NBT": [2],
        "INT": [2],
        "NE": 2,
        "E": {1: 1.0e-5, 2: 2.0e7},
        "ND": {1: 0, 2: 0},
        "NA": {1: 1, 2: 1},
        "NEP": {1: 2, 2: 2},
        "Ep": {1: {1: 0.0, 2: 1.0e6}, 2: {1: 0.0, 2: 2.0e6}},
        "b": {
            1: {1: {0: 1.0e-6, 1: 0.1}, 2: {0: 0.0, 1: 0.0}},
            2: {1: {0: 5.0e-7, 1: 0.2}, 2: {0: 0.0, 1: 0.0}},
        },
    }


def _law7():
    table = {"NBT": [2], "INT": [2], "Ep": [0.0, 1.0e6], "f": [1.0e-6, 0.0]}
    return {
        "NE": 2,
        "E_interpol": {"NBT": [2], "INT": [2]},
        "E": {1: 1.0e-5, 2: 2.0e7},
        "NMU": {1: 2, 2: 2},
        "mu_interpol": {j: {"NBT": [2], "INT": [2]} for j in (1, 2)},
        "mu": {j: {1: -1.0, 2: 1.0} for j in (1, 2)},
        "table": {j: {k: copy.deepcopy(table) for k in (1, 2)} for j in (1, 2)},
    }


def _particles(section, X, name, zap, awp, laws, table, distributions=None):
    """Subsections nu = 0, 1, ... of one particle (X = 'N' or 'G')."""
    distributions = distributions or {}
    section[f"ZAP{X}"] = {nu: zap for nu in range(len(laws))}
    section[f"AWP{X}"] = {nu: awp for nu in range(len(laws))}
    section[f"LIP{X}"] = {nu: nu for nu in range(len(laws))}
    section[f"LAW{X}"] = {nu: law for nu, law in enumerate(laws)}
    section[name] = {}
    for nu in range(len(laws)):
        sub = {"NBT": [2], "INT": [2], "Eint": list(_E)}
        sub[table] = (
            [0.125 * (nu + 1), 0.25 * (nu + 1)] if table != "yi" else [1.0, 1.0]
        )
        if nu in distributions:
            sub["distribution"] = distributions[nu]()
        section[name][nu] = sub


def _section(JP, MT=18):
    return {
        "MAT": 9228,
        "MF": 6,
        "MT": MT,
        "ZA": 92235.0,
        "AWR": 233.0248,
        "JP": JP,
        "LCT": 1,
    }


def _jp11():
    # as in ENDF/B-VIII.1: nu = 0 with LAW = 0, then LAW = -5 (neutrons)
    # and LAW = -15 (photons), spectra in MF5 and MF15
    s = _section(11)
    _particles(s, "N", "neutron", 1.0, 1.0, [0, -5, -5, -5], "pn")
    _particles(s, "G", "photon", 0.0, 0.0, [0, -15, -15, -15, -15], "pg")
    return s


def _jp22():
    # JPX = 2: the spectra of the nu particles with LAW = 1 or 7
    s = _section(22)
    _particles(s, "N", "neutron", 1.0, 1.0, [0, 1, 1], "pn", {1: _law1, 2: _law1})
    _particles(s, "G", "photon", 0.0, 0.0, [0, 7, 7], "pg", {1: _law7, 2: _law7})
    return s


def _jp1(photon):
    # JPN = 1, JPP = 0: the photons omitted, or one usual subsection
    s = _section(1)
    _particles(s, "N", "neutron", 1.0, 1.0, [0, -5, -5], "pn")
    if photon is not None:
        law = {"LAW=1": (1, _law1), "LAW=7": (7, _law7)}[photon]
        _particles(s, "G", "photon", 0.0, 0.0, [law[0]], "yi", {0: law[1]})
    return s


def _jp10(neutron):
    # JPN = 0, JPP = 1: the neutrons omitted, or one usual subsection
    s = _section(10)
    if neutron is not None:
        law = {"LAW=1": (1, _law1), "LAW=7": (7, _law7)}[neutron]
        _particles(s, "N", "neutron", 1.0, 1.0, [law[0]], "yi", {0: law[1]})
    _particles(s, "G", "photon", 0.0, 0.0, [0, -15, -15], "pg")
    return s


CASES = {
    "JP=11": _jp11,
    "JP=22 LAW=1 and 7": _jp22,
    "JP=1 photons omitted": lambda: _jp1(None),
    "JP=1 usual photon LAW=1": lambda: _jp1("LAW=1"),
    "JP=1 usual photon LAW=7": lambda: _jp1("LAW=7"),
    "JP=10 neutrons omitted": lambda: _jp10(None),
    "JP=10 usual neutron LAW=1": lambda: _jp10("LAW=1"),
    "JP=10 usual neutron LAW=7": lambda: _jp10("LAW=7"),
}


def _endf_dict(section):
    section["NK"] = len(section.get("neutron", {})) + len(section.get("photon", {}))
    return {6: {section["MT"]: section}}


def _strip(x):
    if isinstance(x, dict):
        return {k: _strip(v) for k, v in x.items() if k != "__linenum"}
    if isinstance(x, (list, tuple)):
        return [_strip(v) for v in x]
    return x


def _lines(written):
    return written.splitlines() if isinstance(written, str) else list(written)


def _parsers():
    return (
        EndfParserPy(ignore_missing_tpid=True),
        EndfParserCpp(ignore_missing_tpid=True),
    )


@pytest.mark.parametrize("case", list(CASES))
def test_both_parsers_agree_and_roundtrip(case):
    endf_dict = _endf_dict(CASES[case]())
    py, cpp = _parsers()
    text = _lines(py.write(endf_dict))
    assert _lines(cpp.write(endf_dict)) == text
    read_py = py.parse("\n".join(text))
    read_cpp = cpp.parse("\n".join(text))
    assert _strip(read_py) == _strip(read_cpp)
    assert _strip(read_py[6][18]) == _strip(endf_dict[6][18])
    assert _lines(py.write(read_py)) == text
    assert _lines(cpp.write(read_cpp)) == text


@pytest.mark.parametrize("case", list(CASES))
def test_subsections_add_up_to_nk_and_tables_are_named(case):
    endf_dict = _endf_dict(CASES[case]())
    py, _ = _parsers()
    section = py.parse("\n".join(_lines(py.write(endf_dict))))[6][18]
    neutrons = section.get("neutron", {})
    photons = section.get("photon", {})
    assert len(neutrons) + len(photons) == section["NK"]
    JPN, JPP = section["JP"] % 10, section["JP"] // 10
    for subsections, JPX, name in ((neutrons, JPN, "pn"), (photons, JPP, "pg")):
        for sub in subsections.values():
            assert (name if JPX > 0 else "yi") in sub


@pytest.mark.parametrize("ParserCls", [EndfParserPy, EndfParserCpp])
def test_other_positive_law_stops(ParserCls):
    section = _jp11()
    section["LAWN"][2] = 2
    with pytest.raises(Exception, match="only LAW=1 or LAW=7"):
        ParserCls(ignore_missing_tpid=True).write(_endf_dict(section))


@pytest.mark.parametrize("ParserCls", [EndfParserPy, EndfParserCpp])
def test_jp_positive_outside_fission_stops(ParserCls):
    section = _jp11()
    section["MT"] = 16
    with pytest.raises(Exception, match="only for fission observables"):
        ParserCls(ignore_missing_tpid=True).write(_endf_dict(section))
