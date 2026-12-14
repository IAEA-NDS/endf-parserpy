############################################################
#
# Author(s):       Daniel Lopez Aldama
# Email:           dlopezaldama@gmail.com
# Creation date:   2026/12/07
# Last modified:   2026/12/07
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""Tests of the ``errorr`` flavor (covariance tapes of NJOY ERRORR).

The tapes in ``tests/testdata/errorr`` were written by NJOY2016-IAEA/NDS
vers(06Dec26), LANL-30 groups, from ENDF/B-VIII.0 U-235, ENDF/B-VIII.1
U-238 and the IRDFF-II zinc file:

- ``u235_e80_mf31``: nu-bar covariances (mfcov=31), MF3 and MF33;
- ``u235_e80_mf34_legord1``: mu-bar covariances (mfcov=34), MF3/MF34 MT251;
- ``u235_e80_mf34_legord2_il0_1``: laboratory Legendre moments up to
  legord=2 with the (0,l) blocks (il0=1), MT251 and MT291;
- ``u235_e80_mf34_legord2_il0_2``: as above with il0=2, also MT295
  (sigma*a_l) and the orders from 0;
- ``u235_e80_mf35``: fission spectrum covariances (mfcov=35), MF5 and MF35;
- ``u238_e81_mf34_mt51_il0_1`` and ``..._il0_2``: first inelastic level
  (mt34=51), MT254, MT292 and MT296;
- ``zn_irdff2_mf40``: radionuclide production covariances (mfcov=40),
  MF3 and MF40 with two products (Cu-64, Cu-67) of MT5; a variant with a
  single product and IZAP, LFS and IZAM1 set to 0 is made from it.

Both parsers read each tape, give the same dictionary and write it back
with the same values (NJOY writes some numbers without exponent).
"""

from pathlib import Path

import pytest

from endf_parserpy import EndfParserCpp, EndfParserPy


TESTDATA = Path(__file__).parent / "testdata" / "errorr"

TAPES = {
    "u235_e80_mf31": -11,
    "u235_e80_mf34_legord1": -11,
    "u235_e80_mf34_legord2_il0_1": -11,
    "u235_e80_mf34_legord2_il0_2": -11,
    "u235_e80_mf35": -12,
    "u238_e81_mf34_mt51_il0_1": -11,
    "u238_e81_mf34_mt51_il0_2": -11,
    "zn_irdff2_mf40": -14,
}

# a reaction with several products: the MF3 and MF40 sections repeat the MT
LIST_FORM = {"zn_irdff2_mf40"}


def _path(name):
    return str(TESTDATA / (name + ".errorr"))


def _form(name):
    return "list" if name in LIST_FORM else "dict"


def _parsers(name):
    kwargs = {
        "endf_format": "errorr",
        "ignore_missing_tpid": True,
        "material_form": _form(name),
    }
    return EndfParserPy(**kwargs), EndfParserCpp(**kwargs)


def _strip(x):
    if isinstance(x, dict):
        return {k: _strip(v) for k, v in x.items() if k != "__linenum"}
    if isinstance(x, (list, tuple)):
        return [_strip(v) for v in x]
    return x


def _float(text):
    text = text.strip()
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        for i in range(len(text) - 1, 0, -1):
            if text[i] in "+-" and text[i - 1] not in "eE":
                return float(text[:i] + "e" + text[i:])
        raise


def _same_values(lines, written):
    """The data lines (MT > 0) have the same control columns and values."""
    a = [x for x in lines if x[72:75].strip() not in ("", "0")]
    b = [x for x in written if x[72:75].strip() not in ("", "0")]
    assert len(a) == len(b)
    for x, y in zip(a, b):
        assert x[66:75] == y[66:75]
        for c in range(0, 66, 11):
            u, v = _float(x[c : c + 11]), _float(y[c : c + 11])
            assert abs(u - v) <= 1e-6 * max(abs(u), abs(v), 1e-30)


def _material(name, parser=None):
    if parser is None:
        parser = _parsers(name)[0]
    return parser.parsefile(_path(name))


def _sections(material):
    """{(MF, MT): [sections]} of a material in either form."""
    out = {}
    if isinstance(material, list):
        for s in material:
            out.setdefault((s["MF"], s["MT"]), []).append(s)
    else:
        for mf, secs in material.items():
            for mt, s in secs.items():
                out.setdefault((mf, mt), []).append(s)
    return out


@pytest.mark.parametrize("name", list(TAPES))
def test_both_parsers_agree_and_write_the_same_values(name):
    py, cpp = _parsers(name)
    lines = open(_path(name)).read().splitlines()
    read_py = py.parsefile(_path(name))
    read_cpp = cpp.parsefile(_path(name))
    assert _strip(read_py) == _strip(read_cpp)
    written = py.write(read_py)
    assert cpp.write(read_cpp) == written
    _same_values(lines, written)


@pytest.mark.parametrize("name", list(TAPES))
def test_kind_of_tape(name):
    secs = _sections(_material(name))
    assert secs[(1, 451)][0]["ITAPE"] == TAPES[name]


def test_mf31_nubar_covariances():
    secs = _sections(_material("u235_e80_mf31"))
    assert {(33, 452), (33, 455), (33, 456)} <= set(secs)


def test_mf34_mubar():
    secs = _sections(_material("u235_e80_mf34_legord1"))
    mf34 = secs[(34, 251)][0]
    assert (mf34["NL"], mf34["NBLK"]) == (1, 1)
    sub = mf34["subsection"][1]
    assert (sub["MT1"], sub["L"], sub["L1"], sub["NG"]) == (251, 1, 1, 30)


def test_mf34_legendre_moments_il0_1():
    secs = _sections(_material("u235_e80_mf34_legord2_il0_1"))
    mf3 = secs[(3, 291)][0]
    assert (mf3["LMIN"], mf3["LEGORD"]) == (1, 2)
    assert sorted(mf3["AL"]) == [1, 2]
    # a_1 is the mu-bar of MT251
    mubar = secs[(3, 251)][0]["SIG"]
    assert [mf3["AL"][1][i] for i in mubar] == [mubar[i] for i in mubar]
    mf34 = secs[(34, 291)][0]
    orders = [(b["L"], b["L1"]) for b in mf34["subsection"].values()]
    assert orders == [(0, 1), (0, 2), (1, 1), (1, 2), (2, 2)]
    # MF34/MT251 is the (1,1) subsection of MF34/MT291
    b251 = secs[(34, 251)][0]["subsection"][1]
    b291 = list(mf34["subsection"].values())[2]
    assert _strip(b251["COV"]) == _strip(b291["COV"])


@pytest.mark.parametrize(
    "name, mts",
    [
        ("u235_e80_mf34_legord2_il0_2", (291, 295)),
        ("u238_e81_mf34_mt51_il0_2", (292, 296)),
    ],
)
def test_mf34_il0_2(name, mts):
    secs = _sections(_material(name))
    for mt in mts:
        mf3 = secs[(3, mt)][0]
        assert (mf3["LMIN"], mf3["LEGORD"]) == (0, 2)
        orders = [(b["L"], b["L1"]) for b in secs[(34, mt)][0]["subsection"].values()]
        assert orders == [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)]
    # a_0 = 1
    assert set(secs[(3, mts[0])][0]["AL"][0].values()) == {1.0}


def test_mf34_first_inelastic_level():
    secs = _sections(_material("u238_e81_mf34_mt51_il0_1"))
    assert {(3, 254), (3, 292), (34, 254), (34, 292)} <= set(secs)


def test_mf35_fission_spectrum():
    secs = _sections(_material("u235_e80_mf35"))
    mf5 = secs[(5, 18)][0]
    assert mf5["EFMEAN"] == 2.0e6
    assert abs(sum(mf5["CHI"].values()) - 1.0) < 1e-4
    assert secs[(35, 18)][0]["subsection"][1]["MT1"] == 18


def test_mf40_products():
    secs = _sections(_material("zn_irdff2_mf40"))
    assert [s["IZAP"] for s in secs[(3, 5)]] == [29064, 29067]
    mf40 = secs[(40, 5)]
    assert [s["IZAP"] for s in mf40] == [29064, 29067]
    assert [s["NK"] for s in mf40] == [2, 1]
    partners = [v["IZAM1"] for v in mf40[0]["subsection"].values()]
    assert partners == [mf40[0]["IZAM"], mf40[1]["IZAM"]]


@pytest.mark.parametrize("ParserCls", [EndfParserPy, EndfParserCpp])
def test_mf40_with_several_products_needs_the_list_form(ParserCls):
    parser = ParserCls(endf_format="errorr", ignore_missing_tpid=True)
    with pytest.raises(Exception, match='material_form="list"'):
        parser.parsefile(_path("zn_irdff2_mf40"))


@pytest.mark.parametrize("ParserCls", [EndfParserPy, EndfParserCpp])
def test_mf40_with_a_single_product_and_zeros(ParserCls):
    # a single product per reaction (one isomer), with 0 for IZAP, LFS
    # and IZAM1: read in the dict form
    writer = EndfParserPy(
        endf_format="errorr", ignore_missing_tpid=True, material_form="list"
    )
    sections = []
    for s in writer.parsefile(_path("zn_irdff2_mf40")):
        if s["MF"] in (3, 40):
            if s["IZAP"] == 29067:
                continue
            s["IZAP"] = s["LFS"] = 0
        if s["MF"] == 40:
            s["NK"] = 1
            s["subsection"] = {1: s["subsection"][1]}
            s["subsection"][1]["IZAM1"] = 0.0
        sections.append(s)
    lines = writer.write(sections)
    parser = ParserCls(endf_format="errorr", ignore_missing_tpid=True)
    material = parser.parse(lines)
    assert (material[3][5]["IZAP"], material[3][5]["LFS"]) == (0, 0)
    mf40 = material[40][5]
    assert (mf40["IZAP"], mf40["LFS"], mf40["NK"]) == (0, 0, 1)
    assert mf40["subsection"][1]["IZAM1"] == 0.0
    assert parser.write(material) == lines
