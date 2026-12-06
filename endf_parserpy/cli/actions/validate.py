############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2024/10/06
# Last modified:   2026/11/23
# License:         MIT
# Copyright (c) 2024-2026 International Atomic Energy Agency (IAEA)
#
############################################################

from ..cmd_utils import (
    add_common_cmd_parser_args,
    cli_message,
    get_endf_parser,
    open_endf_file,
    parse_failure_detail,
)
from endf_parserpy import EndfParserCpp
from endf_parserpy.tape.endf_file import _line_starts
from endf_parserpy.tape.framing import _check_framing_and_index
from endf_parserpy.utils.tape_structure import section_label
from endf_parserpy.utils.tolerated_mismatches import (
    EndfToleratedMismatchWarning,
    format_tolerated_mismatches,
    parse_and_collect,
)
from glob import glob
from itertools import groupby
import sys
import warnings


COMMAND_NAME = "validate"

STRICT_DEFAULT_ARGS = {
    "ignore_number_mismatch": False,
    "ignore_zero_mismatch": False,
    "ignore_varspec_mismatch": False,
    "accept_spaces": False,
    "ignore_blank_lines": False,
    "ignore_send_records": False,
    "ignore_missing_tpid": False,
    "accept_nan_inf": False,
    "accept_d_exponent": False,
    "accept_non_ascii": False,
}


def add_subparser(subparsers):
    parser_validate = subparsers.add_parser(COMMAND_NAME)
    add_common_cmd_parser_args(parser_validate, defaults=STRICT_DEFAULT_ARGS)
    parser_validate.add_argument("files", nargs="+", help="files for validation")


def perform_action(args):
    assert args["subcommand"] == COMMAND_NAME
    parser = get_endf_parser(args)
    fast_parser = get_fast_parser(args)
    files = []
    for fp in args["files"]:
        matches = glob(fp)
        # keep a non-matching pattern or a missing literal path so that it
        # is reported as a failed file rather than silently dropped
        files.extend(matches if matches else [fp])
    retcode = _validate_endf_files(parser, files, fast_parser)
    sys.exit(retcode)


def get_fast_parser(args):
    """Return the parser of the fast validation path, or ``None``.

    It has the options of the parser of the per-section validation,
    except that it produces numpy arrays if numpy is available and
    lists otherwise, unless an array type is requested explicitly; the
    nested dictionaries are not needed to decide whether data parse.
    It also checks the MAT/MF/MT numbers of every line, so that the
    parsing of a section cannot extend into the next one (see
    :func:`_sections_parse_at_once`).

    ``None`` is returned if the Python parser is used (e.g. with
    ``--no-cpp``), which validates section by section as before: it is
    chosen for its detailed log messages, which a failed attempt of the
    fast path would add to, and an instance of it can be left in a
    different state by a failed parse, so that its verdicts are only
    reproduced if it parses exactly the same sequence of sections.
    """
    override = {}
    if args.get("array_type") is None:
        override["array_type"] = "numpy" if _numpy_available() else "list"
    parser = get_endf_parser(
        args, override, cpp_only_args={"validate_control_records": True}
    )
    if not isinstance(parser, EndfParserCpp):
        return None
    return parser


def _numpy_available():
    try:
        import numpy  # noqa: F401
    except ImportError:
        return False
    return True


def _sections_parse_at_once(endf_file, material, keys, fast_parser, tolerated=None):
    """Return whether the sections ``keys`` of ``material`` parse in one call.

    The sections are parsed as one tape built by
    :meth:`EndfFile._sections_tape`: every section has exactly the text
    with which the per-section validation parses it alone, and the
    FEND/MEND/TEND records are generated as there, so the framing
    records of the file are not checked here either; they are checked
    once per file by :func:`_framing_detail`. As the C++ parser of the fast
    path checks the MAT/MF/MT numbers of every line, the parsing of a
    section cannot read the lines of another one; all sections must be
    present in the result.

    If the sections parse and ``tolerated`` is a dictionary, it receives
    the mismatches tolerated in each section (see
    :func:`_validate_sections`), with the lines counted in the file.
    """
    try:
        offsets = {}
        text = endf_file._sections_tape(material.position, keys, offsets)
        result, mismatches = parse_and_collect(fast_parser, text)
        if isinstance(result, list):
            labels = {section_label(s)[1:] for s in result}
            if not all(key in labels for key in keys):
                return False
        elif not all(mt in result.get(mf, ()) for mf, mt in keys):
            return False
    except Exception:  # noqa: BLE001
        return False
    if tolerated is not None and mismatches:
        # the lines of the tape at which the sections start, counted
        # only here, where they are needed
        starts = _line_starts(text, offsets)
        by_section = {}
        for m in mismatches:
            by_section.setdefault((m.mf, m.mt), []).append(m)
        for (mf, mt), section_mismatches in by_section.items():
            first = starts.get((mf, mt))
            if first is not None:
                section_mismatches = endf_file._mismatches_in_file_lines(
                    material.position, mf, mt, section_mismatches, first
                )
            tolerated[(material.position, mf, mt)] = section_mismatches
    return True


# the number of problems with the framing records given in a report
MAX_FRAMING_PROBLEMS = 10

# the options of the parsers that the check of the framing records follows
_FRAMING_OPTIONS = (
    "ignore_send_records",
    "ignore_blank_lines",
    "ignore_missing_tpid",
    "accept_non_ascii",
    "accept_spaces",
    "accept_d_exponent",
)


def _framing_detail(parser, file):
    """Describe the problems with the framing records of ``file``.

    Return ``(detail, index)``: ``detail`` is ``None`` if there is no
    problem (or if the file cannot be read, which opening it reports).
    The framing records (SEND, FEND, MEND and TEND) are checked as by
    :func:`~endf_parserpy.tape.check_framing`, with the options of
    ``parser`` that relax these checks in a full parse (e.g.
    ``ignore_send_records``). At most :data:`MAX_FRAMING_PROBLEMS`
    problems are listed, with the line of the file at which they are
    found. The check runs in the scan that builds the
    :class:`~endf_parserpy.tape.TapeIndex` of the file, which is
    returned as ``index`` for opening the file (``None`` if the scan
    fails, e.g. for a missing file or a tape without a tape head).
    """
    opts = getattr(parser, "read_opts", None) or {}
    kwargs = {name: bool(opts.get(name) or False) for name in _FRAMING_OPTIONS}
    # the rules of the tape structure of the flavor of the parser
    kwargs["tape_structure"] = getattr(parser, "tape_structure", None)
    try:
        problems, index, _ = _check_framing_and_index(file, **kwargs)
    except OSError:
        return None, None
    if not problems:
        return None, index
    lines = [str(problem) for problem in problems[:MAX_FRAMING_PROBLEMS]]
    more = len(problems) - MAX_FRAMING_PROBLEMS
    if more > 0:
        lines.append(f"... and {more} more")
    detail = "framing records (SEND/FEND/MEND/TEND):\n" + "\n".join(lines)
    return detail, index


# whether a file may pass by one parse of the whole file (see
# _passes_in_one_parse); False forces the scan and the per-MF path for
# every file, e.g. to compare the reports of both paths
WHOLE_FILE_PARSE = True


def _passes_in_one_parse(parser, file, fast_parser):
    """Return whether ``file`` passes by one parse of the whole file.

    The file is parsed once by ``fast_parser`` (with all checks of the
    MAT/MF/MT numbers and of the framing records of the C++ parser), in
    the list form. It passes if the parse succeeds, the file holds one
    material and no mismatch was tolerated; then the framing check, the
    :class:`EndfFile` and the parses of its MFs would find no problem
    either and report nothing (see ``test_cli_validate_whole_file.py``).
    Otherwise ``False`` is returned, and the file is validated as
    without this step, so that the report is the same.

    The step is taken only with the C++ parser, the strict defaults of
    validate for the options of the framing check (see
    ``_FRAMING_OPTIONS``) and a tape structure with the rules of
    ENDF-6, in which the sections of a material are in ascending order
    and cannot repeat (all flavors except ``gendf`` and ``gamendf``), as only then the
    parser checks the framing records as strictly as the framing check.
    """
    if not WHOLE_FILE_PARSE or not isinstance(fast_parser, EndfParserCpp):
        return False
    tape_structure = getattr(fast_parser, "tape_structure", None)
    if tape_structure is None or not tape_structure.is_endf6:
        return False
    for p in (parser, fast_parser):
        opts = getattr(p, "read_opts", None) or {}
        if any(opts.get(name) for name in _FRAMING_OPTIONS):
            return False
    tolerated = []
    try:
        # the list of the sections as returned by the C++ module, without
        # a warning about tolerated mismatches, which are collected
        sections = fast_parser._parse_endf_file(
            str(file), None, None, fast_parser._cpp_read_opts, tolerated
        )
        if tolerated:
            return False
        # the MAT numbers of the sections other than the tape head
        mats = {label[0] for label in map(section_label, sections) if label[1] != 0}
    except Exception:  # noqa: BLE001
        return False
    return len(mats) == 1


def _validate_file(parser, file, fast_parser=None, tolerated=None):
    """Validate the framing records and every section of ``file``.

    Returns ``(ok, detail)``; ``detail`` is ``None`` on success and a
    human-readable failure description otherwise. If ``tolerated`` is a
    dictionary, it receives the mismatches tolerated by the options of
    the parser (see :func:`_validate_sections`). The framing records
    of the whole file are checked first (see :func:`_framing_detail`).
    Then the file is opened as an :class:`EndfFile`, so single- and
    multi-material files are validated the same way -- a tape is valid
    only if its framing records are valid and every section of every
    material parses. If both fail, the report gives the problems with
    the framing records, followed by the first failure of the sections.

    If ``fast_parser`` is given, all sections of an MF of a material are
    first parsed by it in a single call (see
    :func:`_sections_parse_at_once`). Only if that fails, the sections of
    this MF are parsed one by one with ``parser`` as without
    ``fast_parser``, which then decides whether they are valid and
    describes the failure. As the sections are visited in the same
    order as without ``fast_parser``, the first failing section is the
    same.

    Before all this, a file of one material may pass by one parse of
    the whole file with ``fast_parser`` (see :func:`_passes_in_one_parse`).
    """
    if _passes_in_one_parse(parser, file, fast_parser):
        return True, None
    framing, index = _framing_detail(parser, file)
    ok, detail = _validate_sections(parser, file, fast_parser, index, tolerated)
    if framing is None:
        return ok, detail
    if detail is None:
        return False, framing
    return False, framing + "\n\n" + detail


def _validate_sections(parser, file, fast_parser, index=None, tolerated=None):
    """Validate every section of every material of ``file``.

    The part of :func:`_validate_file` that opens the file as an
    :class:`EndfFile` and parses the sections; returns ``(ok, detail)``.
    ``index`` is the :class:`~endf_parserpy.tape.TapeIndex` of the file
    built by :func:`_framing_detail`, or ``None`` to build it here (with
    the error of the index if it cannot be built).

    If ``tolerated`` is a dictionary, it receives the mismatches tolerated
    by the options of the parsers (e.g. ``--ignore_zero_mismatch``) in
    each section, as lists of
    :class:`~endf_parserpy.utils.tolerated_mismatches.ToleratedMismatch`
    records with the lines counted in the file, by ``(position of the
    material, MF, MT)``. A section is counted once: by the parse of its
    MF in one call, or, if that fails, by the parse of the section alone.
    """
    kwargs = {} if index is None else {"_index": index}
    try:
        endf_file = open_endf_file(file, parser, on_error="raise", **kwargs)
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    multi = len(endf_file) > 1
    for material in endf_file:
        # a material with sections of the same MF and MT numbers (as the
        # tape structure may allow) is validated section by section, the
        # sections by their position in the material
        repeated = endf_file._index[material.position].has_repeated_sections
        position = 0
        for _, mf_keys in groupby(material.sections(), key=lambda key: key[0]):
            mf_keys = list(mf_keys)
            first = position
            position += len(mf_keys)
            if (
                fast_parser is not None
                and not repeated
                and _sections_parse_at_once(
                    endf_file, material, mf_keys, fast_parser, tolerated
                )
            ):
                continue
            for k, (mf, mt) in enumerate(mf_keys, start=first):
                # the warning about the mismatches tolerated in the section
                # (issued by EndfFile) is caught for the report of the file
                caught = []
                try:
                    with warnings.catch_warnings(record=True) as caught:
                        warnings.simplefilter("always", EndfToleratedMismatchWarning)
                        if repeated:
                            endf_file._section_at(material.position, k)
                        else:
                            material[mf, mt]
                except Exception as exc:  # noqa: BLE001
                    _keep_tolerated(caught, None, None)
                    prefix = (
                        f"material #{material.position} (MAT {material.mat}), "
                        if multi
                        else ""
                    )
                    detail = parse_failure_detail(exc)
                    return False, f"{prefix}section MF={mf}/MT={mt}:\n{detail}"
                _keep_tolerated(caught, tolerated, (material.position, mf, mt))
    return True, None


def _keep_tolerated(caught, tolerated, key):
    """Keep the mismatches of the warnings ``caught`` while a section was
    parsed (by :class:`EndfFile`, with the lines counted in the file) in
    ``tolerated`` under ``key``; issue the other warnings again."""
    mismatches = []
    for w in caught:
        if issubclass(w.category, EndfToleratedMismatchWarning):
            mismatches.extend(getattr(w.message, "mismatches", ()))
        else:
            warnings.warn_explicit(w.message, w.category, w.filename, w.lineno)
    if tolerated is not None and mismatches:
        tolerated[key] = mismatches


def _tolerated_detail(tolerated):
    """The report of the mismatches tolerated in a file (see
    :func:`_validate_sections`), or ``None`` if there are none."""
    mismatches = [m for key in sorted(tolerated) for m in tolerated[key]]
    if not mismatches:
        return None, 0
    return format_tolerated_mismatches(mismatches), len(mismatches)


def _validate_endf_files(parser, files, fast_parser=None):
    any_failed = False
    file_status_list = []
    for file in files:
        tolerated = {}
        ok, detail = _validate_file(parser, file, fast_parser, tolerated)
        status = "ok" if ok else "failed"
        if not ok:
            any_failed = True
            print("\n" + "=" * 80)
            print(f"  Validation of {file} failed for the following reason:\n")
            print(cli_message(detail))
        else:
            # mismatches tolerated as requested by the options (e.g.
            # --ignore_zero_mismatch): the file passes, and they are listed
            report, count = _tolerated_detail(tolerated)
            if report is not None:
                print("\n" + "=" * 80)
                print(
                    f"  Validation of {file} passed with mismatches tolerated "
                    "by the options:\n"
                )
                print(report)
                status += f" ({count} tolerated mismatch{'es' if count != 1 else ''})"
        file_status_list.append((file, status))

    print("\n========== VALIDATION SUMMARY ==========")
    for file_status in file_status_list:
        print(f"{file_status[1]} - {file_status[0]}")
    retcode = 1 if any_failed else 0
    return retcode
