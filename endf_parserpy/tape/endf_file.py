############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2026/05/15
# Last modified:   2026/11/30
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""Lazy, memory-bounded, editable access to a multi-material ENDF file.

:class:`~endf_parserpy.EndfFile` indexes a tape on construction and reads and parses
individual sections from disk only when they are accessed, keeping the
results in bounded caches (see :mod:`endf_parserpy.tape.cache`). A
single section is parsed by wrapping its records in a minimal
single-material tape and handing that to an ordinary parser, so the
parsing engine is used unchanged. Several sections of a material
(:meth:`MaterialView.get_sections <endf_parserpy.tape.MaterialView.get_sections>`)
are parsed together in one such tape (see ``EndfFile._sections_tape``),
with the same results as one by one.

Each material is represented by a :class:`_MaterialSlot` that carries an
edit overlay. Sections can be replaced, added or deleted and materials
can be deleted, appended or reordered; :meth:`EndfFile.export` writes
the edited tape back out and :meth:`EndfFile.to_string` returns it as
text. Untouched sections keep their data records verbatim from disk;
the SEND/FEND/MEND framing and the column 76-80 sequence numbers are
regenerated, so an unedited round trip preserves every data field
byte-for-byte but is not necessarily byte-identical overall -- the same
guarantee the ordinary writer gives.
"""

import functools
import os
import re
import sys
from contextlib import contextmanager
from collections.abc import Mapping

from ..cpp_parsers.endf_parser_cpp import EndfParserCpp
from ..endf_parser_factory import EndfParserFactory
from ..endf_parser_base import EndfParserBase, _normalize_section_selection
from ..utils.accessories import is_numpy_array, recursive_equality_check
from ..utils.tolerated_mismatches import parse_and_collect, warn_tolerated_mismatches
from .address import (
    EndfMaterialPath,
    parse_index_spec,
    parse_section_path,
    section_has,
    walk_section,
)
from .cache import _RawCache, _SectionCache, _Section
from .errors import (
    AmbiguousMaterialError,
    SectionParseError,
    SectionRenderError,
    StaleSourceError,
    TapeStructureError,
)
from .index import TapeIndex
from ..utils.sections import (
    _label as _section_label,
    ambiguous_section_error,
    insertion_index as _insertion_index,
    locate_in_labels,
)
from ..utils.tape_structure import TapeStructure, section_label
from .material import MaterialView, _MaterialSlot, _SectionRef
from .operations import write_tape, write_tape_file, _VALID_ON_ERROR, _FailedUnit
from .records import (
    _control_numbers,
    _control_line,
    _strip_send,
    DEFAULT_TPID_LINE,
    TEND_LINE,
)
from .views import (
    _FrozenMapping,
    _FrozenSequence,
    _LiveMapping,
    _LiveSequence,
    _SectionView,
    _frozen,
    _navigate,
    _own_value,
    _plain,
)


_VALID_MODES = ("index", "load_raw", "parse_all")
_VALID_CHECK_EDITS = ("eager", "deferred")
# _VALID_ON_ERROR is shared with operations.py -- the on_error policy is
# the same concept for EndfFile and for the parse_tape functions.

# sentinel distinguishing "no value given" from an explicit value of None
_UNSET = object()


def _split_lines(raw):
    """Divide the raw text of a section into lines.

    A line ends at ``"\n"`` only, as the records of the structural
    index, and a ``"\r"`` before it (CRLF) is removed; a line ending at
    the end of the text gives no empty line. Any other character, e.g.
    FF (0x0C) or NEL (0x85) in a TEXT record, stays in its line, as when
    the file is parsed directly, so that it is written back unchanged
    (``str.splitlines()`` would divide the line there).
    """
    lines = raw.split("\n")
    if lines[-1] == "":
        lines.pop()
    if "\r" in raw:
        lines = [line[:-1] if line.endswith("\r") else line for line in lines]
    return lines


# Line numbers in the messages of the parsers (see _message_in_file_lines):
# the pattern (the line number is its second group), the number of the
# first line (1) and the replacement of the match for a line of the
# end records added to the section ({record} is FEND, MEND or TEND), or
# None if the message cannot refer to these records
_INPUT_LINE_PATTERNS = (
    (
        re.compile(r"\b(line )(\d+)(, column \d+ (?:\(MAT/MF/MT|of the input))"),
        1,
        None,
    ),
    (
        re.compile(r"^(Line )(\d+)(: )", re.MULTILINE),
        1,
        "Line after the section ({record} record added to parse it alone): ",
    ),
    (re.compile(r"(Hint: line )(\d+)( is longer than 80 columns)"), 1, None),
    (
        re.compile(r"(End of the data reached after line )(\d+)()"),
        1,
        "End of the data reached after the section and the end records added "
        "to parse it alone",
    ),
    (
        re.compile(r"(in control record of line )(\d+)(\.)"),
        1,
        "in control record of the {record} record added after the section.",
    ),
    (re.compile(r"^(Line )(\d+)( is a blank line\.)", re.MULTILINE), 1, None),
    (
        re.compile(r"^(-------- Line )(\d+)( -----------)$", re.MULTILINE),
        1,
        "-------- Line after the section ({record} record added to parse it "
        "alone) -----------",
    ),
)
_ADDED_END_RECORDS = ("FEND", "MEND", "TEND")


def _message_in_file_lines(message, first_line, lines):
    """Translate the line numbers in a message of a parser to file lines.

    The message is that of an error raised while parsing the tape built
    by :meth:`EndfFile._mini_tape` for a section, which starts at line
    ``first_line`` (counting from 1) of the file and has the raw lines
    ``lines`` (see :func:`_split_lines`). The tape is the TPID line
    followed by these lines and the added FEND, MEND and TEND records,
    so that line ``n`` of the tape (counting from 1) is line
    ``first_line + n - 2`` of the file for ``2 <= n <= len(lines) + 1``;
    the line of an added end record is named as such. Only the line
    numbers of the messages known to give them are translated.
    """

    def replace(match, first, beyond):
        n = int(match.group(2)) + 1 - first
        if n < 2:
            # the TPID record, the first line of the file and of the tape
            return match.group(0)
        if n <= len(lines) + 1:
            return match.group(1) + str(first_line + n - 2) + match.group(3)
        k = n - len(lines) - 2
        if beyond is None or k >= len(_ADDED_END_RECORDS):
            return match.group(0)
        return beyond.format(record=_ADDED_END_RECORDS[k])

    for pattern, first, beyond in _INPUT_LINE_PATTERNS:
        message = pattern.sub(lambda m: replace(m, first, beyond), message)
    return message


def _section_of(material, mf, mt):
    """The section MF/MT of a material parsed from a tape of the tape head
    and one section, in either form."""
    if isinstance(material, list):
        for section in material:
            if section_label(section)[1:] == (mf, mt):
                return section
        raise KeyError((mf, mt))
    return material[mf][mt]


def _parses_sections_apart(parser):
    """Whether ``parser`` parses each section of a tape as if it were the
    only section of the tape, so that several sections can be parsed in
    one call (see :meth:`EndfFile._get_slot_sections`).

    :class:`~endf_parserpy.EndfParserPy` divides the tape into its
    sections by the MAT/MF/MT numbers of the lines before it parses
    them. :class:`~endf_parserpy.EndfParserCpp` reads a section with its
    recipe and then its SEND record, whose MAT and MF numbers it checks:
    a section that reads beyond its own lines ends at the SEND record of
    a later section, which is then missing from the result. With
    ``ignore_send_records`` (and without ``validate_control_records``,
    which checks the numbers of every line), the SEND record is optional
    and its numbers are not checked, so this does not hold. For other
    parsers it is not known.
    """
    if isinstance(parser, EndfParserCpp):
        opts = parser.read_opts
        return not opts.get("ignore_send_records") or bool(
            opts.get("validate_control_records")
        )
    # the module is imported if the parser is an EndfParserPy
    module = sys.modules.get("endf_parserpy.interpreter.endf_parser")
    return module is not None and isinstance(parser, module.EndfParserPy)


def _sections_of_result(result, keys):
    """The sections ``keys`` (``(MF, MT)`` pairs) of a material parsed
    from a tape built by :meth:`EndfFile._sections_tape`, by key, in
    either form; ``None`` unless the result holds exactly these sections
    (and the tape head)."""
    if isinstance(result, list):
        found = {}
        for section in result:
            label = section_label(section)[1:]
            if label == (0, 0):
                continue
            if label in found:
                return None
            found[label] = section
    else:
        found = {
            (mf, mt): section
            for mf, mtdic in result.items()
            if mf != 0
            for mt, section in mtdic.items()
        }
    if len(found) != len(keys) or not all(key in found for key in keys):
        return None
    return found


def _value_match(field, value, tol):
    if tol and isinstance(field, (int, float)) and isinstance(value, (int, float)):
        return abs(field - value) <= tol
    if is_numpy_array(field) or is_numpy_array(value):
        # element-wise; ``==`` on an array has no single truth value
        return recursive_equality_check(field, value, set())
    return field == value


@functools.lru_cache(maxsize=32)
def _frees_order(ts):
    """Whether the tape structure ``ts`` frees the order of the sections
    of a material: the MF numbers or the MT numbers of an MF need not be
    ascending. Computed once per tape structure (an immutable, hashable
    object), not once per :class:`EndfFile`, which matters for many small
    files."""
    return not (ts.mf_ascending and all(ts.mt_ascending(mf) for mf in range(100)))


def _tpid_or_default(index):
    """The tape head record of ``index``, or the default one.

    An index built with ``ignore_missing_tpid=True`` from a tape without
    a tape head has no TPID record; text and dictionaries synthesized
    from such a file use the default tape head, so that they are valid
    ENDF-6 regardless (as ``write_tape`` does).
    """
    line = index.tpid_line
    return line if line is not None else DEFAULT_TPID_LINE


class _CurrentMaterials:
    """Adapter over the current slot list for material-selector resolution.

    Exposes the ``__len__`` and ``by_mat`` that
    :meth:`EndfMaterialPath.resolve_material` needs, so a material
    selector resolves against the *current* (possibly edited) material
    order rather than the on-disk index.
    """

    def __init__(self, slots):
        self._slots = slots

    def __len__(self):
        return len(self._slots)

    def by_mat(self, mat):
        return [i for i, s in enumerate(self._slots) if s.mat == mat]


class FailedSection(_FailedUnit):
    """Internal placeholder for a section that could not be parsed.

    When the :class:`~endf_parserpy.EndfFile` was opened with ``on_error="mark"`` a
    section that fails to parse is kept as a :class:`FailedSection` so
    that the bulk operations (:meth:`~endf_parserpy.EndfFile.query`,
    :meth:`~endf_parserpy.EndfFile.build_index`, :meth:`~endf_parserpy.EndfFile.export`) can skip it
    or write it back verbatim instead of aborting. Accessing such a
    section directly (``endf_file[path]`` or ``material[mf, mt]``)
    raises :class:`~endf_parserpy.tape.SectionParseError`, with this object's
    :attr:`exception` kept as the cause; a :class:`FailedSection` is
    therefore never handed back to the caller.

    Attributes
    ----------
    exception : Exception
        The exception raised while parsing the section.
    raw_lines : list[str]
        The raw lines of the section.
    position : int
        Position of the material the section belongs to.
    mf, mt : int
        The MF/MT numbers of the section.
    """

    def __init__(self, exception, raw_lines, position, mf, mt):
        super().__init__(exception, raw_lines)
        self.position = position
        self.mf = mf
        self.mt = mt

    def __repr__(self):
        return (
            f"FailedSection(position={self.position}, MF={self.mf}, "
            f"MT={self.mt}, exception={self.exception!r})"
        )


def _line_starts(text, offsets):
    """The lines (counting from 1) of ``text`` at which the sections
    start, by ``(MF, MT)``, from their offsets in ``text`` (see
    :meth:`EndfFile._sections_tape`)."""
    starts = {}
    line = 1
    pos = 0
    for key, offset in sorted(offsets.items(), key=lambda item: item[1]):
        line += text.count("\n", pos, offset)
        pos = offset
        starts[key] = line
    return starts


class EndfFile:
    """Lazy, memory-bounded, editable view of a multi-material ENDF file.

    The file is indexed on construction (see :class:`~endf_parserpy.TapeIndex`).
    Section data is read from disk and parsed only on access and is then
    held in bounded caches. Materials are addressed by zero-based
    position::

        with EndfFile("tape.endf") as endf_file:
            material = endf_file[0]         # a MaterialView
            section = material[3, 2]        # parsed MF=3/MT=2 section
            material[3, 2] = section        # edit it back in
            endf_file.export("edited.endf")

    Parameters
    ----------
    filename : str or os.PathLike
        Path to the ENDF file.
    parser : EndfParserBase, optional
        Engine used to parse and write sections. Defaults to
        ``EndfParserFactory.create(select="fastest")``.
    mode : {"index", "load_raw", "parse_all"}
        ``"index"`` (default) only builds the index. ``"load_raw"`` also
        pre-reads section text into the raw cache; ``"parse_all"`` also
        parses every section. The cache budgets still apply, so these
        modes pre-warm the caches rather than guarantee residency.
    parsed_cache_bytes, raw_cache_bytes : int
        Budgets, in raw-text-equivalent bytes, for the parsed-section
        and raw-text caches.
    on_error : {"raise", "mark"}
        What happens to a section that fails to parse. Accessing it
        directly (``endf_file[path]`` or ``material[mf, mt]``) raises
        :class:`~endf_parserpy.tape.SectionParseError` in both modes. With ``"mark"`` (the
        default), the section is marked as failed, and :meth:`query` and
        :meth:`build_index` skip the material for a field of this
        section; with ``"raise"``, they raise
        :class:`~endf_parserpy.tape.SectionParseError` as well. :meth:`export` writes a
        section that was not edited back verbatim in both modes.
    check_edits : {"eager", "deferred"}
        When the recipe-conformity of an edited section is checked.
        ``"eager"`` (the default) renders every edited section through
        the parser's writer immediately, so a malformed edit raises at
        the offending assignment, and a retrieved section is a read-only
        (frozen) view. ``"deferred"`` accepts every edit, marking the
        section dirty, and checks conformity only at :meth:`export` /
        :meth:`to_string` or :meth:`invalid_edits`; a retrieved section
        is then a live write-through view.
    verify_source : bool
        If true, the file's size and mtime are checked against the
        index before every disk read; a change raises
        :class:`~endf_parserpy.tape.StaleSourceError`.
    ignore_missing_tpid : bool
        If true, a file whose first record is already a section record
        (instead of the tape head demanded by the ENDF-6 format) is
        accepted; the record starts the first material and the index
        has no TPID record (see :meth:`TapeIndex.from_file`). Text and
        dictionaries synthesized from such a file carry the default
        tape head. The option is independent of the identically named
        option of the parsers, which governs record parsing; pass it to
        both for a fully lenient treatment of such files.

    Notes
    -----
    An :class:`~endf_parserpy.EndfFile` is not safe for concurrent use from several
    threads: its caches, material list and edit overlays are plain,
    unguarded state, so any access racing with another is undefined.
    Use one :class:`~endf_parserpy.EndfFile` per thread.
    """

    def __init__(
        self,
        filename,
        *,
        parser=None,
        mode="index",
        parsed_cache_bytes=64 << 20,
        raw_cache_bytes=64 << 20,
        on_error="mark",
        check_edits="eager",
        verify_source=False,
        ignore_missing_tpid=False,
        _index=None,
    ):
        # _index: the TapeIndex of the file if it was built before, from the
        # same scan as the check of its framing records (see
        # endf-cli validate), with the same ignore_missing_tpid
        if mode not in _VALID_MODES:
            raise ValueError(f"mode must be one of {_VALID_MODES}, got {mode!r}")
        if on_error not in _VALID_ON_ERROR:
            raise ValueError(
                f"on_error must be one of {_VALID_ON_ERROR}, got {on_error!r}"
            )
        if check_edits not in _VALID_CHECK_EDITS:
            raise ValueError(
                f"check_edits must be one of {_VALID_CHECK_EDITS}, got "
                f"{check_edits!r}"
            )
        self._path = os.fspath(filename)
        self._parser = parser or EndfParserFactory.create(select="fastest")
        if not isinstance(self._parser, EndfParserBase):
            raise TypeError(
                f"parser must be an EndfParserBase instance (as created by "
                f"EndfParserFactory.create()), got {type(self._parser).__name__}"
            )
        self._on_error = on_error
        self._check_edits = check_edits
        self._verify_source = verify_source
        # the tape structure of the parser (see TapeStructure): the framing
        # of the sections handed to it and written, the order of the
        # sections and whether a section may repeat in a material
        self._init_tape_structure()
        if _index is None:
            _index = TapeIndex.from_file(
                self._path,
                ignore_missing_tpid=ignore_missing_tpid,
                tape_structure=self._ts,
            )
        self._index = _index
        self._materials = [
            _MaterialSlot(e.position, e.mat, e.za, e.awr) for e in self._index
        ]
        self._raw_cache = _RawCache(raw_cache_bytes)
        self._section_cache = _SectionCache(parsed_cache_bytes)
        self._material_views = {}
        self._secondary_indexes = {}
        self._read_fh = None
        # line numbers of the section starts (see _section_first_line)
        self._section_lines = None
        self._invalidated = False
        if mode == "load_raw":
            self._preload(parse=False)
        elif mode == "parse_all":
            self._preload(parse=True)

    def _init_tape_structure(self):
        # the tape structure of the parser and whether it frees the order
        self._ts = TapeStructure.from_spec(
            getattr(self._parser, "tape_structure", None)
        )
        self._free_order = _frees_order(self._ts)

    def _ensure_valid(self):
        """Raise if the object was invalidated by an export onto its source.

        After :meth:`export` overwrites the file the :class:`~endf_parserpy.EndfFile`
        was opened from, the structural index no longer matches the
        bytes on disk, so lazily reading any untouched section would
        return garbage. The object is therefore invalidated; every data
        operation raises until the file is re-opened.
        """
        if self._invalidated:
            raise StaleSourceError(
                f"this EndfFile was invalidated when export() overwrote its "
                f"source file {self._path!r}; its structural index no longer "
                f"matches the file on disk -- re-open it with "
                f"EndfFile({self._path!r})"
            )

    def _preload(self, parse):
        # a whole-tape operation: read every section through a single
        # held file handle instead of reopening the file per section
        with self._read_session():
            for entry in self._index:
                for mf, mt in list(entry.sections):
                    if parse:
                        self._get_section(entry.position, mf, mt)
                    else:
                        self._get_raw(entry.position, mf, mt, entry.sections[(mf, mt)])

    # -- polymorphic item protocol -------------------------------------
    #
    # ``[]``, ``[]=``, ``del`` and ``in`` accept either an integer
    # material position or an EndfMaterialPath (string or object). The
    # path may stop at a material, a section or a field; see the design
    # note docs/design/endf_file_path_addressing.md.

    def __len__(self):
        self._ensure_valid()
        return len(self._materials)

    def _material_view(self, slot):
        """Return the (cached) :class:`~endf_parserpy.tape.MaterialView` of a slot."""
        view = self._material_views.get(slot)
        if view is None:
            view = MaterialView(self, slot)
            self._material_views[slot] = view
        return view

    def _remove_material(self, position):
        """Delete the material at ``position`` and drop its cached view.

        Dropping the :class:`~endf_parserpy.tape.MaterialView` keeps ``_material_views`` from
        accumulating entries for materials that no longer exist; an
        external reference to the view stays valid as an *invalid* view
        (its :attr:`~MaterialView.position` then raises). The named
        secondary indexes are dropped too -- see :meth:`_invalidate_indexes`.
        """
        slot = self._materials.pop(position)
        slot.removed = True
        self._material_views.pop(slot, None)
        self._invalidate_indexes()

    def _invalidate_indexes(self):
        """Drop the cached secondary indexes after a structural edit.

        :meth:`build_index` keys its result by tape position, so adding,
        removing or reordering materials would silently leave a stored
        index pointing at the wrong materials. Rather than let it go
        stale, any structural edit clears it; rebuild it afterwards.
        """
        self._secondary_indexes.clear()

    def _resolve_key(self, key):
        """Resolve a path key to ``(position, mf, mt, subpath, k)``.

        ``mf`` is ``None`` for a material-depth path; ``subpath`` is
        ``None`` unless the path reaches into a section. ``mf`` and ``mt``
        are the label of the section, and ``k`` the occurrence of the
        label if the material has several sections with it (else
        ``None``); a section selected by its position or occurrence is
        resolved to them. The errors of the section selection propagate.
        """
        position, mp = self._resolve_material_key(key)
        if mp.depth == "material":
            return position, None, None, None, None
        mf, mt, k = self._locate_slot_section(
            self._materials[position],
            mp.mf,
            mp.mt,
            mp.section_occurrence,
            mp.section_position,
        )
        return position, mf, mt, mp.subpath, k

    def _resolve_material_key(self, key):
        mp = key if isinstance(key, EndfMaterialPath) else EndfMaterialPath(key)
        if mp.depth == "mf":
            raise ValueError(
                f"{mp!r} addresses a whole MF file; MF-level addressing is "
                "not supported -- address a section as material/MF/MT"
            )
        return mp.resolve_material(_CurrentMaterials(self._materials)), mp

    def __getitem__(self, key):
        """Return the material, section or field addressed by ``key``.

        ``key`` is an integer material position or an
        :class:`EndfMaterialPath` (string or object). A material-depth
        path yields a :class:`~endf_parserpy.tape.MaterialView`, a section-depth path a
        section view and a field-depth path the value at that field.
        """
        self._ensure_valid()
        if isinstance(key, int):
            return self._material_view(self._materials[key])
        if not isinstance(key, (str, EndfMaterialPath)):
            raise TypeError(
                "EndfFile is indexed by an integer material position or an "
                "EndfMaterialPath (string or object); use by_mat() or "
                "by_za() for other lookups"
            )
        position, mf, mt, subpath, k = self._resolve_key(key)
        slot = self._materials[position]
        if mf is None:
            return self._material_view(slot)
        return self._located_view(slot, mf, mt, k, subpath)

    def __setitem__(self, key, value):
        """Assign the section or field addressed by an :class:`EndfMaterialPath`.

        A section-depth path replaces or adds a whole section; a
        field-depth path edits one field within it. Whole materials
        cannot be assigned -- use :meth:`append_material`.
        """
        self._ensure_valid()
        if isinstance(key, int):
            raise ValueError(
                "a whole material cannot be assigned by position; use "
                "append_material() to add a material"
            )
        if not isinstance(key, (str, EndfMaterialPath)):
            raise TypeError(
                "EndfFile is indexed by an integer material position or an "
                "EndfMaterialPath (string or object)"
            )
        position, mp = self._resolve_material_key(key)
        slot = self._materials[position]
        if mp.depth == "material":
            raise ValueError(
                "a whole material cannot be assigned; use append_material() "
                "to add a material"
            )
        if mp.section_position is None and mp.section_occurrence is None:
            # a label: replaced if present, added if not
            mf, mt, k = mp.mf, mp.mt, None
        else:
            mf, mt, k = self._locate_slot_section(
                slot, mp.mf, mp.mt, mp.section_occurrence, mp.section_position
            )
        subpath = mp.subpath
        if subpath is None:
            self._set_slot_section(slot, mf, mt, value, k)
        else:
            self._set_slot_field(slot, mf, mt, subpath, value, k)

    def __delitem__(self, key):
        """Delete the material, section or field addressed by ``key``."""
        self._ensure_valid()
        if isinstance(key, int):
            self._remove_material(key)
            return
        if not isinstance(key, (str, EndfMaterialPath)):
            raise TypeError(
                "EndfFile is indexed by an integer material position or an "
                "EndfMaterialPath (string or object)"
            )
        position, mf, mt, subpath, k = self._resolve_key(key)
        slot = self._materials[position]
        if mf is None:
            self._remove_material(position)
            return
        if subpath is None:
            self._delete_slot_section(slot, mf, mt, k)
        else:
            self._delete_slot_field(slot, mf, mt, subpath, k)

    def __contains__(self, key):
        """Whether ``key`` resolves to a present material/section/field.

        An ``int`` is tested as a material position. A malformed path or
        an ambiguous bare-MAT selector is genuinely ill-posed and
        propagates its :class:`ValueError` / :class:`~endf_parserpy.tape.AmbiguousMaterialError`
        rather than being answered ``False``. A field-depth path whose
        section cannot be parsed answers ``False`` -- the field is not
        reachable -- regardless of the ``on_error`` mode.
        """
        self._ensure_valid()
        if isinstance(key, int):
            return -len(self._materials) <= key < len(self._materials)
        if not isinstance(key, (str, EndfMaterialPath)):
            return False
        try:
            position, mf, mt, subpath, k = self._resolve_key(key)
        except (KeyError, IndexError):
            return False
        slot = self._materials[position]
        if mf is None:
            return True
        return self._slot_has(slot, mf, mt, k, subpath)

    def _slot_has(self, slot, mf, mt, k, subpath):
        """Whether a material has the located section MF/MT (``k``: see
        :meth:`_locate_slot_section`) and, with ``subpath``, the field."""
        if (mf, mt) not in self._slot_section_keys_set(slot):
            return False
        if subpath is None:
            return True
        try:
            section = self._get_located(slot, mf, mt, k)
        except (KeyError, SectionParseError):
            return False
        if not isinstance(section, Mapping):
            return False  # an unparsable (FailedSection) or raw section
        return section_has(section, subpath)

    def __iter__(self):
        """Iterate over the materials as :class:`~endf_parserpy.tape.MaterialView` objects."""
        self._ensure_valid()
        for position in range(len(self._materials)):
            yield self._material_view(self._materials[position])

    def materials(self):
        """Return all materials as a list of :class:`~endf_parserpy.tape.MaterialView` objects."""
        return list(self)

    def _position_of(self, slot):
        try:
            return self._materials.index(slot)
        except ValueError:
            raise RuntimeError("this material has been deleted from the tape") from None

    # -- editing -------------------------------------------------------

    def append_material(self, material, *, mat, za=None, awr=None):
        """Append a new material to the tape.

        Parameters
        ----------
        material : Mapping
            A nested ``{MF: {MT: section}}`` mapping, as returned by an
            ordinary ``parsefile``. The ``MF=0`` tape-head entry, if
            present, is ignored.
        mat : int
            ENDF MAT number of the new material.
        za, awr : optional
            Identifiers, used by :meth:`by_za` and the index. They are not
            derived from the material: if they are omitted, they are
            ``None`` for the appended material, which :meth:`by_za` then
            does not find, until the exported tape is opened again.

        Returns
        -------
        MaterialView
            A view of the appended material.

        Notes
        -----
        Under ``check_edits="eager"`` every section of the appended
        material is render-checked immediately, exactly as a section
        assignment is, so a malformed section is rejected here rather
        than at :meth:`export` time.

        The ``mat`` argument must agree with the MAT number the
        material carries in its own records (the ``'MAT'`` key of a
        parsed section, or the control field of a raw section's first
        line); a mismatch is rejected, since the records, not the
        argument, are what gets written to the tape.
        """
        self._ensure_valid()
        mat = int(mat)
        slot = _MaterialSlot(
            original_position=None,
            mat=mat,
            za=None if za is None else int(za),
            awr=None if awr is None else float(awr),
        )
        for mf, mtdic in material.items():
            mf_i = int(mf)
            if mf_i == 0:
                continue  # the MF=0 tape-head entry, if present, is ignored
            for mt, section in mtdic.items():
                mf_mt = (mf_i, int(mt))
                self._check_section_key(*mf_mt)
                if isinstance(section, _SectionView):
                    section = section.detach()
                if not isinstance(section, (Mapping, list)):
                    raise TypeError(
                        f"section MF={mf_mt[0]}/MT={mf_mt[1]} of the appended "
                        "material must be a mapping (parsed) or a list of "
                        "strings (raw)"
                    )
                section_mat = self._section_mat(section)
                if section_mat is not None and section_mat != mat:
                    raise ValueError(
                        f"mat={mat} was given, but section MF={mf_mt[0]}/"
                        f"MT={mf_mt[1]} of the material carries MAT="
                        f"{section_mat}; the two must agree"
                    )
                if self._check_edits == "eager":
                    self._check_section(*mf_mt, section)
                slot.overlay[mf_mt] = section
        self._materials.append(slot)
        self._invalidate_indexes()
        return self[len(self._materials) - 1]

    def reorder(self, order):
        """Reorder the materials of the tape.

        ``order`` is a permutation of ``range(len(self))``: the material
        currently at ``order[i]`` moves to position ``i``.
        """
        self._ensure_valid()
        order = list(order)
        if sorted(order) != list(range(len(self._materials))):
            raise ValueError("order must be a permutation of range(len(self))")
        self._materials = [self._materials[i] for i in order]
        self._invalidate_indexes()

    # -- secondary lookups ---------------------------------------------

    def _positions(self, *, mat=_UNSET, za=_UNSET):
        """Tape positions of the materials matching every given criterion.

        A criterion left as ``_UNSET`` is not applied; ``None`` is
        treated as an ordinary value to match, so ``by_za(None)``
        selects the materials whose ZA is unknown. This is the single
        structural-filter loop behind :meth:`by_mat`, :meth:`by_za` and
        :meth:`find`.
        """
        return [
            i
            for i, s in enumerate(self._materials)
            if (mat is _UNSET or s.mat == mat) and (za is _UNSET or s.za == za)
        ]

    def by_mat(self, mat, *, occurrence=None):
        """Return the material with the given MAT number.

        ``occurrence`` (zero-based) selects among several materials that
        share a MAT number, as on a PENDF tape. Without it, a MAT number
        that is not unique raises :class:`~endf_parserpy.tape.AmbiguousMaterialError`.
        """
        self._ensure_valid()
        positions = self._positions(mat=mat)
        if not positions:
            raise KeyError(f"no material with MAT={mat}")
        if occurrence is not None:
            return self[positions[occurrence]]
        if len(positions) > 1:
            raise AmbiguousMaterialError(
                f"MAT={mat} matches {len(positions)} materials at positions "
                f"{positions}; pass occurrence=0..{len(positions) - 1}"
            )
        return self[positions[0]]

    def by_za(self, za):
        """Return a list of materials with the given ZA identifier."""
        self._ensure_valid()
        return [self[i] for i in self._positions(za=za)]

    def find(self, *, mat=None, za=None):
        """Return a list of materials matching every given criterion.

        This is the structural lookup; a criterion left as ``None`` is
        not applied. For lookups by a parsed section field, see
        :meth:`query`.
        """
        self._ensure_valid()
        criteria = {}
        if mat is not None:
            criteria["mat"] = mat
        if za is not None:
            criteria["za"] = za
        return [self[i] for i in self._positions(**criteria)]

    # -- path-based queries --------------------------------------------

    def get(self, path):
        """Return the material, section or field addressed by ``path``.

        ``path`` is an :class:`EndfMaterialPath` or a string of the form
        ``material[/MF/MT[/field...]]``. This is the explicit-method
        synonym of ``endf_file[path]``: a material-depth path yields a
        :class:`~endf_parserpy.tape.MaterialView`, a section-depth path a section view (see
        ``endf_parserpy.tape.views``) and a field-depth path the value
        at that field. If the addressed section cannot be parsed a
        :class:`~endf_parserpy.tape.SectionParseError` is raised regardless of ``on_error``.
        """
        return self[path]

    def build_index(self, section_path, *, name=None):
        """Build a secondary index over one or several section fields.

        With a single section path -- a string ``"MF/MT[/field...]"`` --
        this parses that section of every material that has it, reads
        the value at the field path and returns a dict
        ``{value: [positions]}``.

        With a list (or tuple) of section paths it builds a *composite*
        index instead: the key is the tuple of the values at the
        respective paths, in the order given, so the result is a dict
        ``{(value0, value1, ...): [positions]}``. A material is indexed
        only if *every* path resolves for it; one that lacks any of the
        addressed sections or fields is skipped. Paths that share an
        ``MF/MT`` section have it parsed only once per material. The key
        shape follows the *argument type*: a one-element list still
        yields one-element-tuple keys.

        One section is parsed per material per distinct ``MF/MT``, so
        the cost grows with the number of materials. With ``name`` the
        result is also stored and reachable via
        :attr:`secondary_indexes`; because the index is keyed by tape
        position, a stored index is dropped whenever a material is
        appended, removed or reordered, and must then be rebuilt.
        """
        self._ensure_valid()
        specs, is_multi = parse_index_spec(section_path)
        mapping = {}
        for position, slot in enumerate(self._materials):
            values = self._collect_index_values(slot, specs)
            if values is None:
                continue
            key = tuple(values) if is_multi else values[0]
            try:
                mapping.setdefault(key, []).append(position)
            except TypeError:
                raise ValueError(
                    f"section path {section_path!r} resolves to a "
                    "non-hashable value; build_index needs scalar field(s)"
                ) from None
        if name is not None:
            self._secondary_indexes[name] = mapping
        return mapping

    def _resolve_query_field(self, slot, mf, mt, subpath):
        """Resolve one section field of a material for the bulk lookups.

        Returns ``(True, value)`` for a field that is present, and
        ``(False, None)`` when the material lacks the section or the
        field, or the section failed to parse under ``on_error="mark"``
        (under ``on_error="raise"`` the failing parse propagates). The
        section is read through the cache, so addressing the same
        ``MF/MT`` more than once does not re-parse it. Shared by
        :meth:`query` and :meth:`build_index`.
        """
        if (mf, mt) not in self._slot_section_keys_set(slot):
            return False, None
        section = self._get_slot_section(slot, mf, mt)
        if isinstance(section, FailedSection):
            return False, None
        if not section_has(section, subpath):
            return False, None
        return True, walk_section(section, subpath)

    def _collect_index_values(self, slot, specs):
        """Return the field values for ``build_index``, or ``None`` to skip.

        ``specs`` is a list of ``(mf, mt, subpath)``. The material is
        skipped (``None`` is returned) when it lacks any of the
        addressed sections or fields, or when a needed section failed to
        parse under ``on_error="mark"``.
        """
        values = []
        for mf, mt, subpath in specs:
            found, value = self._resolve_query_field(slot, mf, mt, subpath)
            if not found:
                return None
            values.append(value)
        return values

    def query(self, section_path, value=_UNSET, *, predicate=None, tol=0.0):
        """Return the materials whose section field matches.

        Pass exactly one of ``value`` (equality, within ``tol`` for
        numbers) or ``predicate`` (a callable applied to the field).
        The predicate receives the field as a section view in
        ``check_edits="eager"`` mode hands it out: a nested ``dict`` or
        ``list`` as a read-only view, a numpy array read-only and a
        scalar as is, so that it cannot change the tape.
        Returns a list of :class:`~endf_parserpy.tape.MaterialView`.
        """
        self._ensure_valid()
        if (value is _UNSET) == (predicate is None):
            raise ValueError("pass exactly one of value or predicate")
        mf, mt, subpath = parse_section_path(section_path)
        matches = []
        for position, slot in enumerate(self._materials):
            found, field = self._resolve_query_field(slot, mf, mt, subpath)
            if not found:
                continue
            if predicate is not None:
                # the field is passed as a frozen view hands it out (a
                # dict or list as a frozen view, a numpy array read-only),
                # so the predicate cannot alter the cached section
                matched = bool(predicate(_frozen(field)))
            else:
                matched = _value_match(field, value, tol)
            if matched:
                matches.append(self[position])
        return matches

    @property
    def secondary_indexes(self):
        """The named secondary indexes built by :meth:`build_index`.

        Emptied whenever a material is appended, removed or reordered,
        since the indexes are keyed by tape position.
        """
        return self._secondary_indexes

    # -- per-material section access (slot-aware) ----------------------

    def _slot_section_keys_set(self, slot):
        if slot.sequence is not None:
            return {(ref.mf, ref.mt) for ref in slot.sequence}
        if slot.original_position is not None:
            keys = set(self._index[slot.original_position].sections)
        else:
            keys = set()
        keys -= slot.deleted
        keys |= set(slot.overlay)
        return keys

    def _slot_section_keys(self, slot):
        """The keys (MF, MT) of the sections of a material: in ascending
        order, or in the order of the file (and the added sections after
        them) if the tape structure frees the order; a section that
        repeats has its key once per section."""
        if slot.sequence is not None:
            return [(ref.mf, ref.mt) for ref in slot.sequence]
        if not self._free_order:
            return sorted(self._slot_section_keys_set(slot))
        keys = []
        if slot.original_position is not None:
            entry = self._index[slot.original_position]
            keys = [key for key, _ in entry.section_list if key not in slot.deleted]
        keys += [key for key in slot.overlay if key not in set(keys)]
        return keys

    def _repeated_count(self, slot, mf, mt):
        """The number of sections MF/MT of the material, if more than one,
        otherwise 0."""
        if slot.sequence is not None:
            n = sum(1 for ref in slot.sequence if (ref.mf, ref.mt) == (mf, mt))
            return n if n > 1 else 0
        if slot.original_position is None:
            return 0
        entry = self._index[slot.original_position]
        if not entry.has_repeated_sections:
            return 0
        n = sum(1 for key, _ in entry.section_list if key == (mf, mt))
        return n if n > 1 else 0

    _SECTION_HINT = "material[{mf}, {mt}, k] or {mf}/{mt}#k"

    def _check_not_repeated(self, slot, mf, mt):
        """Raise :class:`AmbiguousSectionError` if MF/MT, addressed without
        an occurrence, names several sections of the material."""
        n = self._repeated_count(slot, mf, mt)
        if n:
            labels = self._slot_section_keys(slot)
            positions = [p for p, label in enumerate(labels) if label == (mf, mt)]
            raise ambiguous_section_error(
                mf, mt, positions, self._SECTION_HINT.format(mf=mf, mt=mt)
            )

    # -- the ordered sequence of a material (see _MaterialSlot) ---------

    def _ensure_sequence(self, slot):
        """Switch a material to its ordered sequence of sections, keeping
        its state; a no-op if it has one already. The sections added by
        their label are placed by the insertion rule of
        :func:`~endf_parserpy.insert_section`."""
        if slot.sequence is not None:
            return slot.sequence
        refs = []
        if slot.original_position is not None:
            section_list = self._index[slot.original_position].section_list
            for index, (key, _) in enumerate(section_list):
                if key in slot.deleted:
                    continue
                refs.append(_SectionRef(*key, index, slot.overlay.get(key)))
            slot.original_length = len(section_list)
        present = {(ref.mf, ref.mt) for ref in refs}
        for key, section in slot.overlay.items():
            if key not in present:
                labels = [(ref.mf, ref.mt) for ref in refs]
                refs.insert(
                    _insertion_index(labels, key), _SectionRef(*key, None, section)
                )
        slot.overlay = {}
        slot.deleted = set()
        slot.sequence = refs
        return refs

    @staticmethod
    def _refs_of(slot, mf, mt):
        return [ref for ref in slot.sequence if (ref.mf, ref.mt) == (mf, mt)]

    def _ref(self, slot, mf, mt, k):
        """The section MF/MT of a material in its sequence; with ``k`` the
        ``k``-th of several with this label."""
        refs = self._refs_of(slot, mf, mt)
        if not refs:
            raise KeyError(f"this material has no MF={mf}/MT={mt} section")
        if k is None:
            if len(refs) > 1:
                self._check_not_repeated(slot, mf, mt)
            return refs[0]
        return refs[k]

    def _ref_section(self, slot, ref):
        if ref.section is not None:
            return ref.section
        return self._original_section(slot.original_position, ref.index)

    def _original_occurrence(self, position, index):
        """The label of the ``index``-th section of the material at
        ``position`` in the file, and its occurrence if the label repeats
        there (else ``None``)."""
        section_list = self._index[position].section_list
        key = section_list[index][0]
        labels = [label for label, _ in section_list]
        if labels.count(key) == 1:
            return key, None
        return key, labels[:index].count(key)

    def _original_section(self, position, index):
        """Parse the ``index``-th section of the material at ``position``
        in the file (cached by its label and, for a repeated label, by its
        occurrence)."""
        (mf, mt), k = self._original_occurrence(position, index)
        if k is None:
            return self._get_section(position, mf, mt)
        return self._get_repeated_section(position, mf, mt, k)

    def _original_raw(self, position, index):
        """The raw text of the ``index``-th section of the material at
        ``position`` in the file (cached as :meth:`_original_section`)."""
        (mf, mt), k = self._original_occurrence(position, index)
        sec_entry = self._index[position].section_list[index][1]
        if k is None:
            return self._get_raw(position, mf, mt, sec_entry)
        key = (position, mf, mt, k)
        raw = self._raw_cache.get(key)
        if raw is None:
            raw = self._read_span(sec_entry.offset, sec_entry.length)
            self._raw_cache.put(key, raw, sec_entry.length)
        return raw

    def _uses_sequence(self, slot, mf, mt, k, adding=False):
        """Whether an edit of the section MF/MT (``k``: see
        :meth:`_locate_slot_section`) goes through the sequence of the
        material: one of several sections with the same label, a material
        that has its sequence, or a section added to a free-order
        material (placed by the insertion rule)."""
        if slot.sequence is not None or k is not None:
            return True
        return (
            adding
            and self._free_order
            and (mf, mt) not in (self._slot_section_keys_set(slot))
        )

    def _insert_slot_section(self, slot, section, position=None):
        """Insert a section into the sequence of a material (see
        :meth:`MaterialView.insert_section`)."""
        self._ensure_valid()
        if isinstance(section, _SectionView):
            section = section.detach()
        if not isinstance(section, (Mapping, list)):
            raise TypeError(
                "a section must be a mapping (parsed) or a list of strings (raw)"
            )
        mf, mt = _section_label(section)
        self._check_section_key(mf, mt)
        if self._check_edits == "eager":
            self._check_section(mf, mt, section)
        refs = self._ensure_sequence(slot)
        if position is None:
            position = _insertion_index([(ref.mf, ref.mt) for ref in refs], (mf, mt))
        elif not (isinstance(position, int) and 0 <= position <= len(refs)):
            raise IndexError(
                f"section position {position} out of range for an insertion; "
                f"the material has {len(refs)} sections"
            )
        refs.insert(position, _SectionRef(mf, mt, None, section))
        return position

    def _locate_slot_section(
        self, slot, mf=None, mt=None, occurrence=None, position=None
    ):
        """Resolve a section selection of a material to ``(mf, mt, k)``.

        The section is selected by its label (``mf``, ``mt``; with
        ``occurrence`` the ``occurrence``-th section with it) or by its
        ``position`` (the tape head not counted), as by
        :func:`~endf_parserpy.utils.sections.locate_section`. ``k`` is the
        occurrence of the label if the material has several sections with
        it, else ``None``.
        """
        if (
            position is None
            and occurrence is None
            and not self._repeated_count(slot, mf, mt)
        ):
            return mf, mt, None
        labels = self._slot_section_keys(slot)
        if position is None and (mf, mt) not in labels:
            raise KeyError(f"this material has no MF={mf}/MT={mt} section")
        hint = None if mf is None else self._SECTION_HINT.format(mf=mf, mt=mt)
        p = locate_in_labels(labels, mf, mt, occurrence, position, hint)
        label = labels[p]
        if labels.count(label) == 1:
            return label[0], label[1], None
        return label[0], label[1], labels[:p].count(label)

    def _get_located(self, slot, mf, mt, k):
        """The section MF/MT of a material, or with ``k`` the ``k``-th of
        several sections with this label (see :meth:`_locate_slot_section`)."""
        if k is None:
            return self._get_slot_section(slot, mf, mt)
        if slot.sequence is not None:
            return self._ref_section(slot, self._ref(slot, mf, mt, k))
        return self._get_repeated_section(slot.original_position, mf, mt, k)

    def _located_view(self, slot, mf, mt, k, subpath=None):
        section = self._get_located(slot, mf, mt, k)
        touch = None
        if self._check_edits == "deferred" and self._uses_sequence(slot, mf, mt, k):
            # a live view writes through to its own entry of the sequence
            ref = self._ref(slot, mf, mt, k) if slot.sequence is not None else None
            if ref is None:
                self._ensure_sequence(slot)
                ref = self._ref(slot, mf, mt, k)

            def touch(_ref=ref, _section=section):
                _ref.section = _section

        return self._view(slot, mf, mt, section, subpath, touch=touch)

    def _get_repeated_section(self, position, mf, mt, k):
        """Parse the ``k``-th section MF/MT of the material at ``position``
        in the file, one of several with this label."""
        self._ensure_valid()
        key = (position, mf, mt, k)
        cached = self._section_cache.get(key)
        if cached is not None:
            return cached
        entry = self._index[position]
        sec_entry = [e for label, e in entry.section_list if label == (mf, mt)][k]
        raw = self._raw_cache.get(key)
        if raw is None:
            raw = self._read_span(sec_entry.offset, sec_entry.length)
            self._raw_cache.put(key, raw, sec_entry.length)
        section = self._parse_section(entry, mf, mt, raw)
        self._section_cache.put(key, section, sec_entry.length)
        return section

    def _get_slot_section(self, slot, mf, mt):
        self._ensure_valid()
        self._check_not_repeated(slot, mf, mt)
        if slot.sequence is not None:
            return self._ref_section(slot, self._ref(slot, mf, mt, None))
        key = (mf, mt)
        if key in slot.overlay:
            return slot.overlay[key]
        if key in slot.deleted:
            raise KeyError(f"this material has no MF={mf}/MT={mt} section")
        if (
            slot.original_position is None
            or key not in self._index[slot.original_position].sections
        ):
            raise KeyError(f"this material has no MF={mf}/MT={mt} section")
        return self._get_section(slot.original_position, mf, mt)

    # -- several sections of a material at once ---------------------------

    # the largest text (in bytes of the file) of the sections parsed in one
    # call of the parser by _get_slot_sections; a longer section is parsed
    # in a call of its own
    _BATCH_BYTES = 1 << 24

    def _get_slot_sections(self, slot, include=None):
        """The sections of a material selected by ``include``, as views by
        ``(MF, MT)`` (see :meth:`MaterialView.get_sections`)."""
        self._ensure_valid()
        selection = _normalize_section_selection(include, "include")
        labels = self._slot_section_keys(slot)
        if selection is None:
            keys = labels
        else:
            present = set(labels)
            missing = [
                entry
                for entry in dict.fromkeys(selection)
                if isinstance(entry, tuple) and entry not in present
            ]
            if missing:
                names = ", ".join(f"MF={mf}/MT={mt}" for mf, mt in missing)
                raise KeyError(f"this material has no {names} section")
            keys = [key for key in labels if key[0] in selection or key in selection]
        # a label of several sections is ambiguous, as for material[mf, mt]
        seen = set()
        for mf, mt in keys:
            if (mf, mt) in seen:
                self._check_not_repeated(slot, mf, mt)
            seen.add((mf, mt))
        position = slot.original_position
        todo = [
            key
            for key in keys
            if self._from_disk(slot, *key)
            and (position, *key) not in self._section_cache
        ]
        # the parsed sections, held until their views are made, so that
        # none is lost from the cache (see _SectionCache) before
        if len(todo) == 1:
            # a single section is parsed as by material[mf, mt]
            parsed = {todo[0]: self._get_section(position, *todo[0])}
        else:
            parsed = self._parse_sections(position, todo) if todo else {}
        views = {key: self._located_view(slot, *key, None) for key in keys}
        del parsed
        return views

    def _from_disk(self, slot, mf, mt):
        """Whether the section MF/MT of a material (with this label once
        in the material) is the untouched section of the file that
        :meth:`_get_section` parses (and caches by its label)."""
        if slot.original_position is None:
            return False
        if slot.sequence is not None:
            ref = self._refs_of(slot, mf, mt)[0]
            if ref.section is not None or ref.index is None:
                return False
            # a label once in the material and once in the file
            return (
                self._original_occurrence(slot.original_position, ref.index)[1] is None
            )
        return (mf, mt) not in slot.overlay and (mf, mt) in self._index[
            slot.original_position
        ].sections

    def _parse_sections(self, position, keys):
        """Parse the sections ``keys`` (``(MF, MT)`` pairs, in the order of
        the material) of the material at ``position`` of the file and put
        them into the cache, as :meth:`_get_section` would do for each of
        them in turn; returns them by key.

        The sections are parsed in a few calls of the parser, each with
        the tape of :meth:`_sections_tape` holding several sections of at
        most :attr:`_BATCH_BYTES` bytes. If a call fails, or does not give
        exactly its sections, each of its sections is parsed alone by
        :meth:`_get_section`, so that a section that fails to parse is
        treated (``on_error``) and reported exactly as by itself, and
        leaves the other sections unchanged. The tolerated mismatches of
        a section are reported in a warning of its own with the lines of
        the file, as for the section parsed alone.
        """
        entry = self._index[position]
        sections = {}
        with self._read_session():
            batches = [[]]
            size = 0
            for key in keys:
                length = entry.sections[key].length
                if batches[-1] and size + length > self._BATCH_BYTES:
                    batches.append([])
                    size = 0
                batches[-1].append(key)
                size += length
            for batch in batches:
                found = None
                if len(batch) > 1 and _parses_sections_apart(self._parser):
                    found = self._parse_batch(position, batch)
                if found is None:
                    for key in batch:
                        sections[key] = self._get_section(position, *key)
                    continue
                parsed, mismatches = found
                for mf, mt in batch:
                    if mismatches.get((mf, mt)):
                        warn_tolerated_mismatches(
                            mismatches[(mf, mt)], source=self._path
                        )
                    section = parsed[(mf, mt)]
                    self._section_cache.put(
                        (position, mf, mt), section, entry.sections[(mf, mt)].length
                    )
                    sections[(mf, mt)] = section
        return sections

    def _parse_batch(self, position, keys):
        """Parse the sections ``keys`` of the material at ``position`` in
        one call of the parser. Returns the sections and their tolerated
        mismatches (with the lines of the file) by key, or ``None`` if the
        call fails or does not give exactly these sections."""
        offsets = {}
        text = self._sections_tape(position, keys, offsets)
        try:
            result, mismatches = parse_and_collect(self._parser, text)
            found = _sections_of_result(result, keys)
        except Exception:  # noqa: BLE001 -- each section is parsed alone
            return None
        if found is None:
            return None
        parsed = {
            key: _Section(section) if isinstance(section, Mapping) else section
            for key, section in found.items()
        }
        by_section = {}
        if mismatches:
            for m in mismatches:
                by_section.setdefault((m.mf, m.mt), []).append(m)
            if not all(key in parsed for key in by_section):
                return None
            starts = _line_starts(text, offsets)
            by_section = {
                (mf, mt): self._mismatches_in_file_lines(
                    position, mf, mt, section_mismatches, starts[(mf, mt)]
                )
                for (mf, mt), section_mismatches in by_section.items()
            }
        return parsed, by_section

    @staticmethod
    def _check_section_key(mf, mt):
        """Reject an ``(MF, MT)`` that cannot name a material section.

        A material section has ``MF >= 1`` and ``MT >= 1``; ``MF 0`` is
        the tape-head slot and ``MT 0`` marks a SEND record, so assigning
        a section to either would corrupt the written tape.
        """
        if mf < 1 or mt < 1:
            raise ValueError(
                f"MF={mf}/MT={mt} is not a valid section key; a material "
                "section has MF >= 1 and MT >= 1"
            )

    @staticmethod
    def _section_mat(section):
        """The MAT number a material section carries, or ``None``.

        A parsed section is a mapping with a ``'MAT'`` key; a raw
        section is a list of ENDF lines whose first line names the MAT
        in its control field. ``None`` is returned when neither yields
        a usable (positive) value.
        """
        if isinstance(section, Mapping):
            mat = section.get("MAT")
            return None if mat is None else int(mat)
        if isinstance(section, list) and section:
            mat = _control_numbers(section[0])[0]
            return mat if mat > 0 else None
        return None

    def _set_slot_section(self, slot, mf, mt, value, k=None):
        self._ensure_valid()
        self._check_section_key(mf, mt)
        if k is None:
            self._check_not_repeated(slot, mf, mt)
        if isinstance(value, _SectionView):
            value = value.detach()
        if not isinstance(value, (Mapping, list)):
            raise TypeError(
                "a section must be a mapping (parsed) or a list of strings (raw)"
            )
        if self._check_edits == "eager":
            self._check_section(mf, mt, value)
        if self._uses_sequence(slot, mf, mt, k, adding=True):
            refs = self._ensure_sequence(slot)
            if k is None and not self._refs_of(slot, mf, mt):
                labels = [(ref.mf, ref.mt) for ref in refs]
                refs.insert(
                    _insertion_index(labels, (mf, mt)), _SectionRef(mf, mt, None, value)
                )
            else:
                self._ref(slot, mf, mt, k).section = value
            return
        slot.overlay[(mf, mt)] = value
        slot.deleted.discard((mf, mt))

    def _commit_section(self, slot, mf, mt, k, section):
        """Store an edited section MF/MT (``k``: see
        :meth:`_locate_slot_section`) in the material."""
        if self._uses_sequence(slot, mf, mt, k):
            self._ensure_sequence(slot)
            self._ref(slot, mf, mt, k).section = section
            return
        slot.overlay[(mf, mt)] = section
        slot.deleted.discard((mf, mt))

    def _set_slot_field(self, slot, mf, mt, subpath, value, k=None):
        """Read-modify-write a single field within a section.

        Under ``check_edits="eager"`` a deep copy of the section is
        edited and render-checked before it is committed, so a malformed
        result leaves the canonical section untouched. Under
        ``"deferred"`` the canonical section is edited in place and
        marked dirty.
        """
        value = _own_value(value)
        section = self._get_located(slot, mf, mt, k)
        self._require_mapping_section(section, mf, mt)
        if self._check_edits == "eager":
            work = _plain(section)
            self._set_at(work, subpath, value)
            self._check_section(mf, mt, work)
            self._commit_section(slot, mf, mt, k, work)
        else:
            self._set_at(section, subpath, value)
            self._commit_section(slot, mf, mt, k, section)

    def _delete_slot_section(self, slot, mf, mt, k=None):
        if k is None:
            self._check_not_repeated(slot, mf, mt)
        self._ensure_valid()
        if (mf, mt) not in self._slot_section_keys_set(slot):
            raise KeyError(f"this material has no MF={mf}/MT={mt} section")
        if self._uses_sequence(slot, mf, mt, k):
            self._ensure_sequence(slot)
            slot.sequence.remove(self._ref(slot, mf, mt, k))
            return
        slot.overlay.pop((mf, mt), None)
        if (
            slot.original_position is not None
            and (mf, mt) in self._index[slot.original_position].sections
        ):
            slot.deleted.add((mf, mt))

    def _delete_slot_field(self, slot, mf, mt, subpath, k=None):
        """Delete a single field within a section (deferred mode only)."""
        if self._check_edits == "eager":
            raise ValueError(
                "deleting a section field is rejected in check_edits='eager' "
                "mode because the resulting section no longer conforms to "
                "its ENDF recipe; open the EndfFile with "
                "check_edits='deferred', or assign a whole edited section"
            )
        section = self._get_located(slot, mf, mt, k)
        self._require_mapping_section(section, mf, mt)
        self._del_at(section, subpath)
        self._commit_section(slot, mf, mt, k, section)

    def _require_mapping_section(self, section, mf, mt):
        """Raise unless ``section`` is a parsed (mapping) section."""
        if isinstance(section, FailedSection):
            raise self._section_parse_error(
                f"MF={mf}/MT={mt} of the material at position "
                f"{section.position} failed to parse",
                section.position,
                mf,
                mt,
                section.exception,
                section.raw_lines,
            ) from section.exception
        if not isinstance(section, Mapping):
            raise TypeError(
                f"MF={mf}/MT={mt} is a recipe-less (raw) section; it has no "
                "addressable fields"
            )

    @staticmethod
    def _set_at(container, subpath, value):
        parent, last = _navigate(container, subpath)
        parent[last] = value

    @staticmethod
    def _del_at(container, subpath):
        parent, last = _navigate(container, subpath)
        del parent[last]

    def _view(self, slot, mf, mt, section, subpath=None, touch=None):
        """Wrap a canonical section in the mode-dependent view.

        ``check_edits="eager"`` yields a frozen (read-only) view,
        ``"deferred"`` a live write-through view. A
        :class:`FailedSection` raises :class:`~endf_parserpy.tape.SectionParseError`. With a
        ``subpath`` the view is navigated to that field, returning a
        nested view or a bare scalar. ``touch`` is the callback of a live
        view; by default it installs the section into the overlay of the
        material, or into its sequence, if it has one.
        """
        if isinstance(section, FailedSection):
            raise self._section_parse_error(
                f"MF={mf}/MT={mt} of the material at position "
                f"{section.position} failed to parse",
                section.position,
                mf,
                mt,
                section.exception,
                section.raw_lines,
            ) from section.exception
        if self._check_edits == "deferred":
            if touch is None:

                def touch(_slot=slot, _mf=mf, _mt=mt, _section=section):
                    if _slot.sequence is not None:
                        self._touch_in_sequence(_slot, _mf, _mt, _section)
                        return
                    _slot.overlay[(_mf, _mt)] = _section
                    _slot.deleted.discard((_mf, _mt))

            if isinstance(section, Mapping):
                view = _LiveMapping(section, touch)
            else:
                view = _LiveSequence(section, touch)
        else:
            if isinstance(section, Mapping):
                view = _FrozenMapping(section)
            else:
                view = _FrozenSequence(section)
        if subpath is None:
            return view
        return view[subpath]

    def _touch_in_sequence(self, slot, mf, mt, section):
        """Install a section edited through a live view, retrieved before
        the material switched to its sequence, into the sequence."""
        refs = self._refs_of(slot, mf, mt)
        if any(ref.section is section for ref in refs):
            return
        for ref in refs:
            if ref.section is None and ref.index is not None:
                if self._original_section(slot.original_position, ref.index) is section:
                    ref.section = section
                    return
        if len(refs) == 1:
            refs[0].section = section

    def _check_section(self, mf, mt, section):
        """Render a section through the writer to check recipe conformity.

        A render failure -- the section does not conform to its ENDF
        recipe -- propagates. Only mapping sections are checked; a
        recipe-less raw section is written verbatim and has no recipe to
        violate.
        """
        if not isinstance(section, Mapping):
            return
        try:
            self._parser.write(
                {0: {0: [_tpid_or_default(self._index)]}, mf: {mt: section}}
            )
        except Exception as exc:
            raise SectionRenderError(
                f"the edited MF={mf}/MT={mt} section does not render to "
                f"valid ENDF-6 text: {exc}"
            ) from exc

    def invalid_edits(self):
        """Return the edited sections that do not conform to their recipe.

        Renders every edited section through the parser's writer and
        returns a list of ``(position, MF, MT, exception)`` tuples, one
        per edited section that fails to render; an empty list means
        every edit is conformant, so ``if not endf_file.invalid_edits()``
        reads as "every edit is valid". Untouched sections are written
        verbatim and are not checked.

        Under ``check_edits="deferred"`` this is the explicit conformity
        check that :meth:`export` and :meth:`to_string` perform
        implicitly; under ``"eager"`` every edit was already checked at
        write time, so it is a near no-op but remains harmless to call.
        """
        report = []
        for position, slot in enumerate(self._materials):
            if slot.sequence is not None:
                edited = [
                    ((ref.mf, ref.mt), ref.section)
                    for ref in slot.sequence
                    if ref.section is not None
                ]
            else:
                edited = list(slot.overlay.items())
            for (mf, mt), section in edited:
                if not isinstance(section, Mapping):
                    continue
                try:
                    self._check_section(mf, mt, section)
                except SectionRenderError as exc:
                    report.append((position, mf, mt, exc))
        return report

    # -- the lazy access path ------------------------------------------

    def _get_raw(self, position, mf, mt, sec_entry):
        key = (position, mf, mt)
        cached = self._raw_cache.get(key)
        if cached is not None:
            return cached
        raw = self._read_span(sec_entry.offset, sec_entry.length)
        self._raw_cache.put(key, raw, sec_entry.length)
        return raw

    def _get_section(self, position, mf, mt):
        key = (position, mf, mt)
        cached = self._section_cache.get(key)
        if cached is not None:
            return cached
        entry = self._index[position]
        sec_entry = entry.sections.get((mf, mt))
        if sec_entry is None:
            raise KeyError(
                f"material at position {position} (MAT={entry.mat}) has "
                f"no MF={mf}/MT={mt} section"
            )
        raw = self._get_raw(position, mf, mt, sec_entry)
        section = self._parse_section(entry, mf, mt, raw)
        self._section_cache.put(key, section, sec_entry.length)
        return section

    def _section_at(self, position, k):
        """Parse the ``k``-th section (counting from 0) of the material at
        ``position`` in the file, also one of several sections with the
        same MF and MT numbers; the section is not cached."""
        self._ensure_valid()
        entry = self._index[position]
        (mf, mt), sec_entry = entry.section_list[k]
        with self._read_session():
            raw = self._read_span(sec_entry.offset, sec_entry.length)
        return self._parse_section(entry, mf, mt, raw)

    def _mini_tape(self, entry, raw, mf=None):
        """Wrap the raw text of a section in a minimal single-material tape.

        The result is a single string, the form in which both parsers
        take a tape, so the ordinary parser can be used unchanged. It is
        the text of the lines ``_split_lines(raw)`` between the TPID and
        the FEND/MEND/TEND records, joined by ``"\n"``. For the usual
        text, without CR characters (e.g. of CRLF line endings), this is
        the text itself, which is therefore not divided and joined again.
        """
        tail = (
            # the FEND record if the tape structure has one after the MF
            (_control_line(entry.mat, 0, 0) + "\n" if self._ts.fend(mf or 0) else "")
            + _control_line(0, 0, 0)  # MEND
            + "\n"
            + TEND_LINE  # TEND
        )
        if "\r" in raw:
            lines = _split_lines(raw)
            return "\n".join([_tpid_or_default(self._index)] + lines + [tail])
        sep = "\n" if raw and not raw.endswith("\n") else ""
        return "".join((_tpid_or_default(self._index), "\n", raw, sep, tail))

    def _sections_tape(self, position, keys, offsets=None):
        """Return one single-material tape holding several sections.

        ``keys`` lists ``(MF, MT)`` sections of the material at
        ``position``, sorted in ascending order. Each section is given
        exactly the text that :meth:`_mini_tape` hands to the parser for
        it alone: its raw text from disk, divided into lines as by
        :func:`_split_lines` if it contains CR characters. The sections
        follow the TPID of the file in the given order, with a FEND
        record after the last section of each MF and the MEND/TEND
        records at the end -- the framing is generated as for
        :meth:`_mini_tape`, the framing records of the file are not
        used. The raw text is read from disk without being cached.
        If ``offsets`` is a dictionary, it receives the offset in the
        returned text at which each section starts, by ``(MF, MT)``
        (see :func:`_line_starts` for the lines).

        The sections of an MF that follow one another in the file (as
        those of a file whose sections are in the order of the index)
        are read as one span: as each of them begins at the start of a
        line, the span is the text of the sections one after another,
        which is checked; other sections, and a span with CR
        characters, are read one by one.
        """
        entry = self._index[position]
        fend = _control_line(entry.mat, 0, 0) + "\n"
        parts = [_tpid_or_default(self._index), "\n"]
        # the length of the text in parts
        size = len(parts[0]) + 1
        prev_mf = None
        start = 0
        with self._read_session():
            while start < len(keys):
                mf = keys[start][0]
                stop = start + 1
                while stop < len(keys) and keys[stop][0] == mf:
                    stop += 1
                if prev_mf is not None and self._ts.fend(prev_mf):
                    parts.append(fend)
                    size += len(fend)
                prev_mf = mf
                group = keys[start:stop]
                start = stop
                secs = [entry.sections[key] for key in group]
                raw = self._mf_span(secs)
                if raw is not None:
                    if offsets is not None:
                        first = secs[0].offset
                        for key, sec in zip(group, secs):
                            offsets[key] = size + sec.offset - first
                    parts.append(raw)
                    size += len(raw)
                    if raw and not raw.endswith("\n"):
                        parts.append("\n")
                        size += 1
                    continue
                for key, sec in zip(group, secs):
                    raw = self._read_span(sec.offset, sec.length)
                    if offsets is not None:
                        offsets[key] = size
                    if "\r" in raw:
                        raw = "".join(line + "\n" for line in _split_lines(raw))
                    elif raw and not raw.endswith("\n"):
                        raw += "\n"
                    parts.append(raw)
                    size += len(raw)
        if prev_mf is not None and self._ts.fend(prev_mf):
            parts.append(fend)
        parts.append(_control_line(0, 0, 0) + "\n" + TEND_LINE)
        return "".join(parts)

    def _mf_span(self, secs):
        """The text of the sections ``secs`` (entries of the index) read
        as one span of the file, or ``None`` if they do not follow one
        another in the file, the span holds a CR character or a section
        but the last does not end with a line ending (see
        :meth:`_sections_tape`)."""
        first = secs[0].offset
        for a, b in zip(secs, secs[1:]):
            if a.length <= 0 or a.offset + a.length != b.offset:
                return None
        last = secs[-1]
        raw = self._read_span(first, last.offset + last.length - first)
        if "\r" in raw:
            return None
        for sec in secs[1:]:
            if raw[sec.offset - first - 1] != "\n":
                return None
        return raw

    def _parse_section(self, entry, mf, mt, raw):
        try:
            mini_tape = self._mini_tape(entry, raw, mf)
            result, mismatches = parse_and_collect(self._parser, mini_tape)
            section = _section_of(result, mf, mt)
        except Exception as exc:
            if self._on_error == "raise":
                raise self._section_parse_error(
                    f"failed to parse MF={mf}/MT={mt} of the material at "
                    f"position {entry.position} (MAT={entry.mat})",
                    entry.position,
                    mf,
                    mt,
                    exc,
                    _split_lines(raw),
                ) from exc
            return FailedSection(exc, _split_lines(raw), entry.position, mf, mt)
        if mismatches:
            warn_tolerated_mismatches(
                self._mismatches_in_file_lines(entry.position, mf, mt, mismatches),
                source=self._path,
            )
        if isinstance(section, Mapping):
            return _Section(section)
        return section  # a section without a recipe stays a list of strings

    def _mismatches_in_file_lines(self, position, mf, mt, mismatches, first=2):
        """The tolerated mismatches of the section MF/MT of the material
        at ``position`` with the lines counted in the file.

        The lines of ``mismatches`` are those of a tape in which the
        section starts at line ``first``, e.g. the tape of
        :meth:`_mini_tape` (``first=2``, after the TPID record). If the
        line of the file at which the section starts is not known (see
        :meth:`_section_first_line`), the lines are counted from the
        first line of the section (counting from 1).
        """
        start = self._section_first_line(position, mf, mt)
        if start is None:
            start = 1
        return [m._replace(line=start + m.line - first) for m in mismatches]

    def _section_parse_error(self, message, position, mf, mt, exc, lines):
        """Return the :class:`~endf_parserpy.tape.SectionParseError` for a section of the file.

        ``exc`` is the exception raised by the parser for the section of
        the material at ``position`` (of the index) with the raw lines
        ``lines``; the line of the file at which the section starts and
        the message of ``exc`` with file line numbers (see
        :func:`_message_in_file_lines`) are attached.
        """
        line = self._section_first_line(position, mf, mt)
        detail = str(exc)
        if line is not None:
            detail = _message_in_file_lines(detail, line, lines)
        return SectionParseError(
            message,
            position=position,
            mat=self._index[position].mat,
            mf=mf,
            mt=mt,
            line=line,
            detail=detail,
        )

    def _section_first_line(self, position, mf, mt):
        """Number (counting from 1) of the line of the file at which a
        section of the index starts, or ``None`` if not known.

        On first use, the lines before every section of the index are
        counted in one pass over the file; this is only done for error
        messages.
        """
        sec_entry = self._index[position].sections.get((mf, mt))
        if sec_entry is None:
            return None
        if self._section_lines is None:
            offsets = sorted(
                s.offset for entry in self._index for s in entry.sections.values()
            )
            section_lines = {}
            count = 0
            pos = 0
            try:
                with open(self._path, "rb") as fh:
                    for offset in offsets:
                        while pos < offset:
                            chunk = fh.read(min(offset - pos, 1 << 24))
                            if not chunk:
                                break
                            count += chunk.count(b"\n")
                            pos += len(chunk)
                        section_lines[offset] = count + 1
            except OSError:
                return None
            self._section_lines = section_lines
        return self._section_lines.get(sec_entry.offset)

    @contextmanager
    def _read_session(self):
        """Hold one file handle open for the duration of the block.

        Disk reads performed inside the block reuse a single handle
        instead of reopening the file per section. Used for whole-tape
        operations; outside such a block every read opens and closes the
        file on its own, which keeps interactive use simple and never
        pins the file open. In a block of a session, the handle of the
        session is used.
        """
        if self._read_fh is not None:
            yield
            return
        with open(self._path, "rb") as fh:
            self._read_fh = fh
            try:
                yield
            finally:
                self._read_fh = None

    def _read_span(self, offset, length):
        if self._verify_source:
            self._check_source()
        fh = self._read_fh
        if fh is None:
            with open(self._path, "rb") as fh:
                fh.seek(offset)
                data = fh.read(length)
        else:
            fh.seek(offset)
            data = fh.read(length)
        # the raw text is kept as a single string; it is divided into
        # lines only where lines are needed (see _assemble)
        return data.decode("latin-1")

    def _check_source(self):
        stat = os.stat(self._path)
        if (
            stat.st_size != self._index.source_size
            or stat.st_mtime_ns != self._index.source_mtime_ns
        ):
            raise StaleSourceError(
                f"the source file {self._path!r} changed after it was indexed"
            )

    # -- write-back ----------------------------------------------------

    def _assemble(self, slot, detach=False, as_dict=False, as_list=False):
        """Build the material ready for the writer.

        Untouched sections are taken verbatim from disk; edited or added
        sections come from the overlay. These are the canonical objects
        of the overlay unless ``detach`` is true, which copies them (see
        :meth:`MaterialView.to_tape_dict`); the lists of lines of the
        untouched sections are new lists in either case. The material is
        a ``{MF: {MT: section}}`` dict, or the list of its sections in
        their order if the tape structure frees the order, the material
        has several sections with the same label, or ``as_list`` is true.
        With ``as_dict``, a material with several sections with the same
        label raises a :class:`TapeStructureError`.
        """
        tpid = [_tpid_or_default(self._index)]
        if as_dict:
            for mf, mt in self._slot_section_keys_set(slot):
                n = self._repeated_count(slot, mf, mt)
                if n:
                    raise TapeStructureError(
                        f"MF={mf}/MT={mt} occurs {n} times in this material; the "
                        "nested form {MF: {MT: section}} holds one section per "
                        "MF/MT; use to_tape_list() for the list form"
                    )
        if slot.sequence is not None:
            sections = [tpid] + [
                self._assembled_ref(slot, ref, detach) for ref in slot.sequence
            ]
            if not as_dict:
                return sections
            material = {0: {0: tpid}}
            for ref, section in zip(slot.sequence, sections[1:]):
                material.setdefault(ref.mf, {})[ref.mt] = section
            return material
        entry = None
        if slot.original_position is not None:
            entry = self._index[slot.original_position]
        repeated = entry is not None and entry.has_repeated_sections
        if as_list or (not as_dict and (self._free_order or repeated)):
            return self._assemble_list(slot, entry, tpid, detach)
        material = {0: {0: tpid}}
        for mf, mt in self._slot_section_keys(slot):
            material.setdefault(mf, {})[mt] = self._assembled_section(
                slot, mf, mt, detach
            )
        return material

    def _assembled_section(self, slot, mf, mt, detach, sec_entry=None):
        if sec_entry is None and (mf, mt) in slot.overlay:
            section = slot.overlay[(mf, mt)]
            # an overlay section is always a parsed mapping or a raw
            # list of lines; a raw list is stripped of any trailing
            # SEND so the writer can re-emit it
            if isinstance(section, list):
                section = _strip_send(section)
            if detach:
                section = _plain(section)
            return section
        if sec_entry is None:
            sec_entry = self._index[slot.original_position].sections[(mf, mt)]
            raw = self._get_raw(slot.original_position, mf, mt, sec_entry)
        else:
            # a repeated section, read without the cache (keyed by MF/MT)
            raw = self._read_span(sec_entry.offset, sec_entry.length)
        return _strip_send(_split_lines(raw))

    def _assembled_ref(self, slot, ref, detach):
        if ref.section is not None:
            section = ref.section
            # a raw list is stripped of any trailing SEND, as in the overlay
            if isinstance(section, list):
                section = _strip_send(section)
            if detach:
                section = _plain(section)
            return section
        raw = self._original_raw(slot.original_position, ref.index)
        return _strip_send(_split_lines(raw))

    def _assemble_list(self, slot, entry, tpid, detach):
        sections = [tpid]
        if entry is not None and entry.has_repeated_sections:
            counts = {}
            for key, _ in entry.section_list:
                counts[key] = counts.get(key, 0) + 1
            for key, sec_entry in entry.section_list:
                if key in slot.deleted:
                    continue
                repeated = counts[key] > 1
                sections.append(
                    self._assembled_section(
                        slot, *key, detach, sec_entry if repeated else None
                    )
                )
            added = [k for k in slot.overlay if k not in counts]
        else:
            added = None
        keys = self._slot_section_keys(slot) if added is None else added
        for mf, mt in keys:
            sections.append(self._assembled_section(slot, mf, mt, detach))
        return sections

    def _check_deferred_edits(self):
        """Render-check the edits before output (deferred mode only).

        Under ``check_edits="deferred"`` a non-conformant edited section
        raises :class:`SectionRenderError` here, before any output is
        produced; under ``"eager"`` every edit was already checked when
        it was made, so this is a no-op.
        """
        if self._check_edits != "deferred":
            return
        report = self.invalid_edits()
        if report:
            position, mf, mt, exc = report[0]
            raise SectionRenderError(
                f"the edited MF={mf}/MT={mt} section of the material at "
                f"position {position} does not render to valid ENDF-6 text "
                f"({len(report)} edited section(s) failed to render); call "
                "invalid_edits() for the full report"
            ) from exc.__cause__

    def _check_materials_have_sections(self):
        """Reject, before output, a material left with no sections.

        A sectionless material is a legal *transient* state -- e.g.
        while every section is deleted to rebuild a material -- but it
        is not valid ENDF: on re-indexing such a material is silently
        dropped. It is therefore rejected at :meth:`export` /
        :meth:`to_string` time, naming the offending position.
        """
        for position, slot in enumerate(self._materials):
            if not self._slot_section_keys_set(slot):
                raise TapeStructureError(
                    f"the material at position {position} has no sections; "
                    "a material must have at least one section to be "
                    "written -- use 'del endf_file[position]' to remove a "
                    "material entirely"
                )

    def _empty_tape_text(self):
        """The ENDF-6 text of this tape once every material is removed.

        A tape with no materials is just its tape head (TPID) followed
        by the tape end (TEND). The original TPID is kept, so an
        emptied tape retains its identity.
        """
        return _tpid_or_default(self._index) + "\n" + TEND_LINE + "\n"

    def _output_materials(self):
        """Yield each material assembled and ready for :func:`write_tape`.

        Each material is produced as a ``{MF: {MT: section}}`` dict, one
        at a time, so a streaming consumer (:func:`write_tape_file`)
        never holds the whole tape in memory. An untouched section is
        assembled from its raw on-disk text -- it is not parsed -- so
        only sections that were actually edited were ever parsed.
        """
        for slot in self._materials:
            yield self._assemble(slot)

    def to_string(self):
        """Return the (possibly edited) tape as an ENDF-6 formatted string.

        Untouched sections keep their data records verbatim from disk
        and edited or added sections are rendered by the parser; in both
        cases the SEND/FEND/MEND framing and the column 76-80 sequence
        numbers are regenerated, so every data field is preserved
        byte-for-byte but the tape is not necessarily byte-identical to
        the input. The result ends with a newline; use
        :meth:`str.splitlines` if a list of lines is needed. A tape from
        which every material has been deleted is written as its tape
        head (TPID) followed by the tape end (TEND).

        This necessarily builds the whole tape in memory; for a large
        tape, write it to a file with :meth:`export`, which is
        memory-bounded.
        """
        self._ensure_valid()
        self._check_deferred_edits()
        self._check_materials_have_sections()
        if not self._materials:
            return self._empty_tape_text()
        with self._read_session():
            return write_tape(self._output_materials(), parser=self._parser)

    def export(self, path, *, overwrite=False):
        """Write the (possibly edited) tape to a file.

        The tape is written one material at a time via a temporary file
        and an atomic replace, so peak memory stays bounded by a single
        material regardless of the tape size. Untouched sections keep
        their data records verbatim from disk (they are not parsed) and
        edited or added sections are rendered by the parser; the
        SEND/FEND/MEND framing and the column 76-80 sequence numbers are
        regenerated either way, preserving every data field byte-for-byte
        without making the tape byte-identical. An existing file is only
        overwritten when ``overwrite=True``. A tape from which every
        material has been deleted is written as its tape head (TPID)
        followed by the tape end (TEND).

        Exporting onto the file the :class:`~endf_parserpy.EndfFile` was opened from is
        permitted, but it leaves the in-memory structural index stale
        (the byte offsets of untouched sections have moved). The object
        is therefore *invalidated*: every subsequent operation raises
        :class:`~endf_parserpy.tape.StaleSourceError`, and the file must be re-opened with a
        new :class:`~endf_parserpy.EndfFile` to continue. Exporting to any other path
        leaves the object usable.
        """
        self._ensure_valid()
        self._check_deferred_edits()
        self._check_materials_have_sections()
        path = os.fspath(path)
        if os.path.exists(path) and not overwrite:
            raise FileExistsError(
                f"file {path} already exists; pass overwrite=True to replace it"
            )
        onto_source = os.path.realpath(path) == os.path.realpath(self._path)
        tmp = path + ".endfparserpy-tmp"
        try:
            if self._materials:
                with self._read_session():
                    write_tape_file(
                        self._output_materials(),
                        tmp,
                        parser=self._parser,
                        overwrite=True,
                    )
            else:
                # every material was deleted: a valid TPID + TEND tape
                # (newline="" keeps the LF terminators verbatim on Windows)
                with open(tmp, "w", newline="", encoding="latin-1") as fh:
                    fh.write(self._empty_tape_text())
            os.replace(tmp, path)
        except BaseException:
            # a failed or interrupted write must not leave the temporary
            # file behind (os.replace has consumed it on success); a
            # cleanup failure must not mask the original error
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        if onto_source:
            # the file the index describes has just been rewritten; the
            # offsets of untouched sections no longer match -- this object
            # can no longer read from disk safely (see _ensure_valid)
            self._invalidated = True

    # -- memory management ---------------------------------------------

    def unload(self, position=None):
        """Drop cached raw text and parsed sections.

        Edits held in the material overlays are not affected. With no
        argument the whole cache is cleared; given a material position,
        only that material's cached data is dropped.
        """
        if position is None:
            self._raw_cache.clear()
            self._section_cache.clear()
            return
        original = self._materials[position].original_position
        if original is not None:
            self._raw_cache.drop_material(original)
            self._section_cache.drop_material(original)

    @property
    def cache_nbytes(self):
        """The current ``(raw, parsed)`` cache sizes in bytes."""
        return self._raw_cache.nbytes, self._section_cache.nbytes

    @property
    def index(self):
        """The underlying :class:`~endf_parserpy.TapeIndex` (describes the file on disk)."""
        return self._index

    @property
    def parser(self):
        """The parser engine used for sections."""
        return self._parser

    # -- context manager -----------------------------------------------

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.unload()
        return False

    def __repr__(self):
        state = " (invalidated)" if self._invalidated else ""
        return f"<EndfFile {self._path!r}: {len(self._materials)} " f"materials{state}>"

    # -- pickling ------------------------------------------------------
    #
    # The index, the material slots (which carry any edits) and the
    # parser are pickled; the caches and named secondary indexes are
    # not. The parser pickles by recipe (see EndfParserBase), so its
    # construction options are preserved across pickling. Any secondary
    # indexes must be rebuilt with build_index() afterwards.

    def __getstate__(self):
        return {
            "path": self._path,
            "parser": self._parser,
            "on_error": self._on_error,
            "check_edits": self._check_edits,
            "invalidated": self._invalidated,
            "verify_source": self._verify_source,
            "raw_cache_bytes": self._raw_cache.max_bytes,
            "parsed_cache_bytes": self._section_cache.max_bytes,
            "index": self._index,
            "materials": self._materials,
        }

    def __setstate__(self, state):
        self._path = state["path"]
        self._parser = state["parser"]
        self._init_tape_structure()
        self._on_error = state["on_error"]
        self._check_edits = state.get("check_edits", "eager")
        self._invalidated = state.get("invalidated", False)
        self._verify_source = state["verify_source"]
        self._index = state["index"]
        self._materials = state["materials"]
        self._raw_cache = _RawCache(state["raw_cache_bytes"])
        self._section_cache = _SectionCache(state["parsed_cache_bytes"])
        self._material_views = {}
        self._secondary_indexes = {}
        self._read_fh = None
        # line numbers of the section starts (see _section_first_line)
        self._section_lines = None
