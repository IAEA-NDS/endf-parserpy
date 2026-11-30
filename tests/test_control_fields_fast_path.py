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

"""The check of the MAT/MF/MT fields of EndfParserCpp skips a line whose
columns 67-75 are those of the last line checked.

EndfParserCpp checks the MAT, MF and MT fields of every line (see
test_strict_control_fields.py). A line whose nine control columns are
those of the last line that passed the check holds the same numbers and
is not checked again; any other line is checked. These tests cover the
cases that such a shortcut could get wrong: valid fields in other forms
than the usual one, on one line or on many lines in a row, lines whose
control columns differ from those of the line before in one byte, and
damaged fields on the first line of a section, on a line in the middle
of a section, on a SEND and on a FEND record, with the sections parsed
and kept as lines (include/exclude) and with ignore_send_records.
"""

from pathlib import Path
import pytest
from endf_parserpy import EndfParserCpp, EndfParserPy
from endf_parserpy.utils.debugging_utils import compare_objects


TESTFILE = Path(__file__).parent / "testdata" / "dec-094_Pu_244.endf"
LINES = TESTFILE.read_text().splitlines()

COLUMNS = {"MAT": (66, 4), "MF": (70, 2), "MT": (72, 3)}


def _indices(ctrl):
    """The indices of the lines with the control columns ctrl."""
    return [i for i, line in enumerate(LINES) if line[66:75] == ctrl]


MF1_MT451 = _indices("3564 1451")
MF1_MT452 = _indices("3564 1452")
MF8_MT457 = _indices("3564 8457")
SEND_MF1 = _indices("3564 1  0")
FEND = _indices("3564 0  0")
SEND_MF8 = _indices("3564 8  0")
TEND = _indices("  -1 0  0")

# the lines whose fields are damaged: the first, the second and a middle
# line of a section, the last line before its SEND record, the SEND and
# the FEND records
RECORDS = {
    "first_451": MF1_MT451[0],
    "second_451": MF1_MT451[1],
    "middle_451": MF1_MT451[len(MF1_MT451) // 2],
    "first_452": MF1_MT452[0],
    "last_452": MF1_MT452[-1],
    "send_452": SEND_MF1[1],
    "fend_1": FEND[0],
    "first_457": MF8_MT457[0],
    "middle_457": MF8_MT457[len(MF8_MT457) // 2],
    "last_457": MF8_MT457[-1],
    "send_457": SEND_MF8[0],
}

FILTERS = [
    {},
    {"include": [(8, 457)]},
    {"include": [1]},
    {"exclude": [(1, 452)]},
    {"exclude": [1]},
    {"exclude": [8]},
]
FILTER_IDS = [
    "full",
    "include_8_457",
    "include_1",
    "exclude_1_452",
    "exclude_1",
    "exclude_8",
]

OPTIONS = [{}, {"ignore_send_records": True}]
OPTION_IDS = ["strict", "ignore_send"]


def _replace(line, field, text):
    start, length = COLUMNS[field]
    assert len(text) == length
    line = line.ljust(75)
    return line[:start] + text + line[start + length :]


def _text(changes):
    """The file with the fields of some lines replaced; changes maps the
    index of a line to a list of (field, text)."""
    lines = list(LINES)
    for i, fields in changes.items():
        for field, text in fields:
            lines[i] = _replace(lines[i], field, text)
    return "\n".join(lines) + "\n"


def _assert_same_data(res, reference):
    # the same data as from the file without the changes, except for the
    # sections kept as lines (whose lines are those of the file)
    for mf in reference:
        for mt in reference[mf]:
            if not isinstance(reference[mf][mt], list):
                assert compare_objects(
                    res[mf][mt], reference[mf][mt], fail_on_diff=False
                ), (mf, mt)


def _assert_accepted(text, options, kwargs):
    cpp = EndfParserCpp(**options)
    py = EndfParserPy(**options)
    res_cpp = cpp.parse(text, **kwargs)
    res_py = py.parse(text, **kwargs)
    assert compare_objects(res_cpp, res_py, fail_on_diff=False)
    _assert_same_data(res_cpp, cpp.parse(_text({}), **kwargs))


# forms of the fields of a line of MF8/MT457, of its SEND record and of
# the TEND record that are not the usual ones (signs, leading zeros,
# blanks after the number) but are accepted
MF8_FORMS = [" 8", "8 ", "+8", "08"]
MT0_FORMS = ["  0", "0  ", " 0 ", "+0 ", " -0", "-0 ", "000", "   "]
TEND_MAT_FORMS = ["  -1", " -1 ", "-1  ", "-001"]


@pytest.mark.parametrize("options", OPTIONS, ids=OPTION_IDS)
@pytest.mark.parametrize("kwargs", FILTERS, ids=FILTER_IDS)
@pytest.mark.parametrize("form", MF8_FORMS)
def test_one_form_on_all_lines_of_a_section(form, kwargs, options):
    # the same form on every line of MF8/MT457 and its SEND record: the
    # columns of the second line are those of the first
    changes = {i: [("MF", form)] for i in MF8_MT457 + SEND_MF8}
    _assert_accepted(_text(changes), options, kwargs)


@pytest.mark.parametrize("options", OPTIONS, ids=OPTION_IDS)
@pytest.mark.parametrize("kwargs", FILTERS, ids=FILTER_IDS)
def test_forms_changing_from_line_to_line(kwargs, options):
    # every line of MF8/MT457 with another form than the line before; the
    # forms differ in one or two bytes (" 8", "8 ", "+8", "08")
    changes = {
        i: [("MF", MF8_FORMS[k % len(MF8_FORMS)])] for k, i in enumerate(MF8_MT457)
    }
    changes[SEND_MF8[0]] = [("MT", MT0_FORMS[1])]
    _assert_accepted(_text(changes), options, kwargs)


@pytest.mark.parametrize("kwargs", FILTERS, ids=FILTER_IDS)
@pytest.mark.parametrize("form", MT0_FORMS)
def test_forms_of_the_send_and_fend_records(form, kwargs):
    changes = {
        SEND_MF1[0]: [("MT", form)],
        SEND_MF1[1]: [("MT", form)],
        SEND_MF8[0]: [("MT", form)],
        FEND[0]: [("MT", form)],
        FEND[1]: [("MT", form)],
    }
    _assert_accepted(_text(changes), {}, kwargs)


@pytest.mark.parametrize("form", TEND_MAT_FORMS)
def test_forms_of_the_tend_record(form):
    _assert_accepted(_text({TEND[0]: [("MAT", form)]}), {}, {})


@pytest.mark.parametrize("kwargs", FILTERS, ids=FILTER_IDS)
def test_one_unusual_line_in_a_section(kwargs):
    # a single line in another form, between lines in the usual form
    i = RECORDS["middle_457"]
    for form in ("+8", "08", "8 "):
        _assert_accepted(_text({i: [("MF", form)]}), {}, kwargs)


def _cpp_error(text, options, kwargs):
    with pytest.raises(RuntimeError) as excinfo:
        EndfParserCpp(**options).parse(text, **kwargs)
    return str(excinfo.value)


def _expected(field, text):
    start, length = COLUMNS[field]
    return (
        f'invalid {field} number field: "{text}" (columns {start + 1}-{start + length})'
    )


def _damaged_in_one_byte(line, field):
    """The field of the line with its last character replaced by "x"."""
    start, length = COLUMNS[field]
    return line.ljust(75)[start : start + length - 1] + "x"


@pytest.mark.parametrize("options", OPTIONS, ids=OPTION_IDS)
@pytest.mark.parametrize("kwargs", FILTERS, ids=FILTER_IDS)
@pytest.mark.parametrize("record", sorted(RECORDS))
@pytest.mark.parametrize("field", sorted(COLUMNS))
def test_field_damaged_in_one_byte(field, record, kwargs, options):
    # the control columns of the line differ from those of the line
    # before (and of the next line) in one byte
    i = RECORDS[record]
    damaged = _damaged_in_one_byte(LINES[i], field)
    text = _text({i: [(field, damaged)]})
    msg = _cpp_error(text, options, kwargs)
    assert msg.startswith(_expected(field, damaged)), msg
    assert f'Line {i + 1}: "{_replace(LINES[i], field, damaged)}"' in msg
    with pytest.raises(Exception):
        EndfParserPy(**options).parse(text, **kwargs)


@pytest.mark.parametrize("kwargs", FILTERS, ids=FILTER_IDS)
@pytest.mark.parametrize("record", ["first_457", "middle_457", "send_457"])
def test_damaged_field_after_unusual_lines(record, kwargs):
    # the lines of MF8/MT457 in the form "+8", one of them damaged in the
    # byte that follows the sign: the columns of the damaged line differ
    # from those of the line before (which passed the check) in one byte
    changes = {i: [("MF", "+8")] for i in MF8_MT457 + SEND_MF8}
    i = RECORDS[record]
    changes[i] = [("MF", "+x")]
    msg = _cpp_error(_text(changes), {}, kwargs)
    assert msg.startswith(_expected("MF", "+x")), msg
    assert f"Line {i + 1}: " in msg


@pytest.mark.parametrize("kwargs", FILTERS, ids=FILTER_IDS)
def test_first_damaged_field_of_a_line_is_named(kwargs):
    # several damaged fields on one line: the MAT field is named first,
    # then the MF field, as before
    i = RECORDS["middle_457"]
    msg = _cpp_error(_text({i: [("MAT", "35x4"), ("MT", "4 7")]}), {}, kwargs)
    assert msg.startswith(_expected("MAT", "35x4")), msg
    msg = _cpp_error(_text({i: [("MF", "8x"), ("MT", "4 7")]}), {}, kwargs)
    assert msg.startswith(_expected("MF", "8x")), msg


def test_damaged_file_after_a_valid_one():
    # a parser that has read a file reads the next one as a new file
    cpp = EndfParserCpp()
    cpp.parse(_text({}))
    i = RECORDS["middle_457"]
    for field, damaged in (("MAT", "35x4"), ("MF", "8x"), ("MT", "45x")):
        with pytest.raises(RuntimeError, match="invalid " + field):
            cpp.parse(_text({i: [(field, damaged)]}))
        cpp.parse(_text({}))
