############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2024/05/29
# Last modified:   2026/11/21
# License:         MIT
# Copyright (c) 2024-2026 International Atomic Energy Agency (IAEA)
#
############################################################

import gc
import importlib
import os
from endf_parserpy.endf_recipes import (
    cpp_module_basename,
    get_tape_structure,
    resolve_endf_flavor,
)
from endf_parserpy.utils.tape_structure import (
    check_material,
    check_nested_material,
    is_list_form,
    to_dict_form,
)
from endf_parserpy.utils.accessories import EndfDict
from endf_parserpy.utils.tolerated_mismatches import (
    BODY_FIELD,
    FIELD_NAMES,
    ToleratedMismatch,
    field_variables,
    warn_tolerated_mismatches,
)
from ..endf_parser_base import (
    EndfParserBase,
    _record_init_kwargs,
    _check_array_type,
    _check_material_form,
    _check_numpy_available,
    _normalize_section_selections,
    _write_via_temporary_file,
)


# the extension module with one entry per build target (see
# endf_parserpy.compiler.compiler._prepare_cpp_parsers_subpackage)
_CPP_MODULE = "endf_parserpy.cpp_parsers._flavors"


def _cpp_module_entry(entry_name):
    """Return the entry of a build target in the C++ module.

    Raises an ``ImportError`` if the module is not available (e.g. not
    compiled) or has no entry of this name.
    """
    module = importlib.import_module(_CPP_MODULE)
    if entry_name not in module._entries:
        raise ImportError(f"{_CPP_MODULE} has no entry `{entry_name}`")
    return getattr(module, entry_name)


class EndfParserCpp(EndfParserBase):
    """Class for parsing and writing ENDF-6 formatted data.

    This class provides functions for (1) parsing ENDF-6 formatted
    data, and (2) converting data given in a :class:`dict` object
    into the ENDF-6 format.
    The ENDF-6 formatted data may be given in a text file, a string
    or a list of strings containing the individual lines. The essential
    methods of this class are :func:`parsefile` and :func:`writefile`.

    This class closely mirrors the functionality of the
    :class:`~endf_parserpy.EndfParserPy` class but relies
    on compiled functions for parsing and writing. Tests indicated
    that these functions are usually at least 50x faster than the
    corresponding functions in the
    :class:`~endf_parserpy.EndfParserPy` class and in some
    cases several hundred times faster.

    Please note that this class may not be usable if the compilation
    of the C++ module codes failed during package installation. Further
    note that most but not all options of the
    :class:`~endf_parserpy.EndfParserPy` class
    are implemented in this class.

    The tape structure of the flavor
    (:func:`~endf_parserpy.endf_recipes.get_tape_structure`) is compiled
    into the C++ module as the default of the options, from which the
    functions of the module read the rules at run time. The module also
    accepts a tape structure in the option ``"tape_structure"``, which
    the functions of a standalone module can be given (see
    :ref:`generating_cpp_code_sec`). This class does not pass it and has
    no ``tape_structure`` argument, as the compiled recipes fix the SEND
    records; it uses the structure of the flavor on the Python side only
    for the default form of a material (``material_form``) and for the
    checks of a material before it is written. A custom tape structure
    goes with custom recipes, in :class:`~endf_parserpy.EndfParserPy`
    (argument ``tape_structure``) or in a standalone module.
    """

    @_record_init_kwargs
    def __init__(
        self,
        ignore_number_mismatch=False,
        ignore_zero_mismatch=True,
        ignore_varspec_mismatch=True,
        accept_spaces=True,
        ignore_blank_lines=False,
        ignore_send_records=False,
        ignore_missing_tpid=False,
        accept_nan_inf=True,
        accept_d_exponent=True,
        accept_non_ascii=True,
        validate_control_records=False,
        load_file_into_memory=True,
        abuse_signpos=False,
        keep_E=False,
        preserve_value_strings=False,
        include_linenum=True,
        array_type="dict",
        skip_intzero=False,
        prefer_noexp=False,
        endf_format="endf6-ext",
        standard_form_on_tie=False,
        material_form=None,
    ):
        """Initializaton of options for parsing and writing ENDF-6 data.

        The process of parsing can be influenced by many options that
        determine how inconsistencies in ENDF-6 formatted data should be
        handled and the degree of flexibility in accepting unusual
        number representations. Parameters pertaining to the parsing process
        are indicated by `(parsing)` in their description.
        The reverse process, writing data into the ENDF-6 format, can also be
        influenced by a variety of options, e.g., impacting the output precision.
        Parameters related to converting data into the ENDF-6 format are
        marked by `(writing)`.


        Parameters
        ------------------
        ignore_number_mismatch: bool
            Tolerate mismatches between numbers in ENDF-6 formatted
            data and the expected numbers according to the ENDF-6 recipes.
            The mismatches tolerated are reported in one
            :class:`~endf_parserpy.EndfToleratedMismatchWarning` per
            call (see :func:`parsefile`).
            *(parsing)*
        ignore_zero_mismatch: bool
            Tolerate non-zero numbers in ENDF-6 formatted data that
            are required to be zero according to ENDF-6 recipes, i.e.
            in the fields given as ``0`` or ``0.0`` in the recipe. A
            variable read before with the value zero and another value
            in a later field is an error, as for any other value.
            The mismatches tolerated are reported in one
            :class:`~endf_parserpy.EndfToleratedMismatchWarning` per
            call (see :func:`parsefile`).
            *(parsing)*
        ignore_varspec_mismatch: bool
            Tolerate distinct numbers that are supposed to be mapped
            to the same symbol name. For the time being, even with this
            option enabled, possible inconsistent variable assignment
            have to be marked with a queston mark in the ENDF-6 recipe.
            The mismatches tolerated are reported in one
            :class:`~endf_parserpy.EndfToleratedMismatchWarning` per
            call (see :func:`parsefile`).
            *(parsing)*
        accept_spaces: bool
            Eliminate spaces in a number before trying to parse it, e.g.
            `1.234 +8` is transformed to `1.234+8`. *(parsing)*
        ignore_blank_lines: bool
            If ``True``, skip blank lines in ENDF-6 formatted input without
            complaining. Otherwise, blank lines will lead to parsing failure.
            *(parsing)*
        ignore_send_records: bool
            If ``True``, the position of the SEND/FEND/MEND/TEND records,
            which end the sections, the MFs, the materials and the tape,
            is not checked: they may be missing or additional, their MAT
            and MF numbers need not be those of the section or material
            they end, and the lines after a TEND record are read. Their
            content is checked as without this option: the fields 1-6
            (columns 1-66) are zero or blank, the MAT/MF/MT fields are
            read as those of the other records and, with
            ``accept_non_ascii=False``, the characters are printable
            ASCII characters. The
            sections of a material must still be in ascending order of
            MF, and of MT within an MF; a material then ends where the
            MAT number changes. *(parsing)*
        ignore_missing_tpid: bool
            If ``True``, the parser will tolerate a missing TPID
            record at the beginning of the file, and :func:`write` and
            :func:`writefile` accept a dictionary without an MF=0/MT=0
            section and write the data without a tape head. If ``False``
            (default), writing such a dictionary raises an error after
            all sections have been written, unless the output is
            restricted with ``exclude`` or ``include``.
            *(parsing, writing)*
        accept_nan_inf: bool
            If ``True`` (default), allow non-finite numeric values
            (``NaN``, ``+inf``, ``-inf`` literals as well as values
            that overflow to ``±inf``) in float fields. If ``False``,
            such values raise an error during parsing. The default
            preserves backward compatibility with the pure-Python
            parser, which has always accepted them. *(parsing)*
        accept_d_exponent: bool
            If ``True`` (default), accept a Fortran double-precision
            exponent introduced by ``D`` or ``d`` in float fields, e.g.
            ``5.438673D-4`` is read as ``5.438673e-4``. Such numbers do
            not conform to the ENDF-6 format but are found in some
            evaluated data files. If ``False``, they raise an error
            during parsing. On writing, the ``D`` character is never
            emitted (output is formatted according to ``keep_E``),
            unless the original string representation is preserved and
            written verbatim (see ``preserve_value_strings``).
            *(parsing)*
        accept_non_ascii: bool
            If ``True`` (default), accept characters outside printable
            ASCII (codes 32 to 126) in the content of lines, i.e. control
            characters such as TAB as well as all bytes from 128 to 255,
            e.g. a Windows-1252 apostrophe (byte 0x92) or the bytes of a
            UTF-8 encoded character in a TEXT record. The ENDF-6 format
            does not allow such characters. If ``False``, parsing raises
            an ``InvalidCharacterError`` at the first such character of a
            line (in a TEXT record, a section read verbatim or any other
            record), naming its line, column, MAT/MF/MT and byte value,
            and writing raises an ``InvalidCharacterError`` naming the
            variable if a text value (or a line of a section given as a
            list of strings) contains such a character. The line ending
            is not checked, and lines of blanks and tabs are blank lines
            (see ``ignore_blank_lines``). Every byte is read as the
            character with the same code (Latin-1) with either setting.
            *(parsing, writing)*
        abuse_signpos: bool
            Permit positive numbers to start in the first character slot
            of an ENDF-6 field, which is usually reserved for the sign,
            to enhance numerical precision. *(writing)*
        keep_E : bool
            If ```True```, include the `e` character in scientific notation,
            e.g. `1.23e-8` instead of `1.23-8`. The inclusion establishes
            compatibility with programming languages different from Fortran
            while the omission enhances numerical precision. *(writing)*
        preserve_value_strings : bool
            If ``True``, also the string representations of float numbers will
            be recorded during the parsing process (via the
            :class:`~endf_parserpy.EndfFloat` class).
            These string representations when available will be used verbatim
            for outputting ENDF-6 formatted data (by any parser, whether it
            was created with ``preserve_value_strings=True`` or not), overruling
            any of the other options provided for controlling the output
            format of floats.
            *(parsing)*
        include_linenum : bool
            Controls whether the 5-digit line number should be
            included at the end of each line. *(writing)*
        array_type : str
            The Python datatype to use for representing arrays read from
            ENDF-6 files. The options are ``"dict"`` (default), ``"list"``
            and ``"numpy"``. The value ``"list_slow"`` is also accepted and
            equivalent to ``"list"``, for compatibility with the
            :class:`~endf_parserpy.EndfParserPy` class. Any other value
            raises a :class:`ValueError`.
            With ``"numpy"``, arrays are indexed as with ``"list"``, but
            arrays of numbers are returned as numpy arrays (the
            ``numpy`` package must be installed, otherwise an
            :class:`ImportError` is raised): arrays of integers as
            ``int64`` arrays and arrays of floats, including the columns of
            TAB1 records, as ``float64`` arrays. A matrix stored in a
            rectangular block of a record, e.g. a covariance matrix in
            MF33 with ``LB=5, LS=0``, is a two-dimensional array; a
            triangular matrix is a list of one-dimensional arrays (its
            rows). Arrays of arrays, e.g. one array per incident energy,
            are lists of numpy arrays, and arrays of other elements, such
            as sections or strings, are lists as with ``"list"``. If
            ``preserve_value_strings=True``, arrays of floats are returned
            as lists, as with ``"list"``, because the original strings
            cannot be stored in a numpy array; arrays of integers are
            still numpy arrays. The type of an array thus depends only on
            the recipe, these two options and the format flags of the
            record (such as ``LS``), not on the numerical values.
            When writing with ``"list"`` or ``"numpy"``, numpy arrays (of
            any integer type for integer fields, of any integer or float
            type for float fields) and lists can be used interchangeably.
            :class:`~endf_parserpy.EndfParserPy` returns the same result
            with ``"numpy"``. *(parsing, writing)*
        skip_intzero: bool
            For numbers written out in decimal notation, eliminate
            the integer part if zero, e.g. `0.12` becomes `.12` to
            increase attainable precision. *(writing)*
        prefer_noexp: bool
            Switch to decimal representation (i.e. non-scientific) if it leads
            to an increase of accuracy, e.g. `1.234567-1` becomes `0.12345678`.
            If both representations are equally accurate, e.g. both exact,
            the decimal one is used as well (`3.007000+3` becomes `3007`),
            unless ``standard_form_on_tie=True``. *(writing)*
        standard_form_on_tie: bool
            Use the special forms of ``prefer_noexp``, ``abuse_signpos``
            and ``skip_intzero`` only where they reproduce the value more
            closely than the standard form, the field written with these
            three options ``False`` (and the other options as given). If
            the standard form is as close, e.g. both are exact, it is
            written instead: 3007 is written as `3.007000+3` rather than
            `3007` (``prefer_noexp``) or `3.0070000+3`
            (``abuse_signpos``), whereas 1062199.8 is still written as
            `1.0621998+6` with ``abuse_signpos=True``. With
            ``prefer_noexp``, ``abuse_signpos`` and ``skip_intzero``,
            every field that is exact in the standard form is written in
            it. Without any of these three options, this option has no
            effect. *(writing)*
        endf_format : str
            Allow the user to pick specific ENDF format flavors.
            The default `endf6-ext` tolerates deviations from the
            ENDF-6 format encountered in some nuclear data libraries.
            Other choices are `endf6` for strict compliance with the
            ENDF-6 formats manual, `jendl` with JENDL specific
            conventions, which are also implemented in `endf6-ext`,
            `pendf` and `errorr` for the PENDF and ERRORR files of
            NJOY2016, `gendf` for its GENDF files and `test` for the
            tests of the package;
            ``endf_parserpy.endf_recipes.list_endf_flavors()`` lists
            them all. A layout version, e.g. `endf6-ext@0.19`, keeps the layout of
            the dictionaries of a flavor when the flavor changes it
            (see :ref:`layout_versions_sec`).
        validate_control_records : bool
            If ``True``, the C++ parser strictly verifies that the
            MAT / MF / MT control record fields in every line of an
            ENDF-6 section are consistent with the surrounding section
            structure. This includes the sections read verbatim (left
            out by ``include`` or ``exclude``, or without a recipe):
            their lines must have the MAT number of their first line,
            and their SEND records the MAT and MF numbers of the
            section. Off by default; only the Python parser performs
            this validation unconditionally. The MAT / MF / MT fields
            of a line longer than 80 columns, e.g. of a TEXT record
            with a multi-byte character, whose columns are shifted,
            are always checked. *(parsing, C++ only)*
        load_file_into_memory : bool
            If ``True`` (default), :func:`parsefile` reads the complete
            file into memory before parsing it, which makes parsing
            faster, in particular of files with many short sections,
            but requires additional memory of the size of the file.
            If ``False``, the file is read piecewise while it is parsed.
            The result is the same in both cases. Strings passed to
            :func:`parse` are always parsed in place. The Python parser
            always reads the complete file. *(parsing, C++ only)*
        material_form : Union[None, str]
            The form of a material returned by :func:`parse` and
            :func:`parsefile`: ``"dict"``, ``"list"`` or ``None``
            (default), the form of the tape structure of the flavor (see
            the same argument of :class:`~endf_parserpy.EndfParserPy`).
            The tape structure is that of the flavor
            (:func:`~endf_parserpy.endf_recipes.get_tape_structure`; see
            the description of the class).
            *(parsing)*
        """
        _check_array_type(array_type)
        _check_numpy_available(array_type)
        _check_material_form(material_form)
        self.material_form = material_form
        self.read_opts = {
            "ignore_number_mismatch": ignore_number_mismatch,
            "ignore_zero_mismatch": ignore_zero_mismatch,
            "ignore_varspec_mismatch": ignore_varspec_mismatch,
            "accept_spaces": accept_spaces,
            "ignore_blank_lines": ignore_blank_lines,
            "ignore_send_records": ignore_send_records,
            "ignore_missing_tpid": ignore_missing_tpid,
            "accept_nan_inf": accept_nan_inf,
            "accept_d_exponent": accept_d_exponent,
            "accept_non_ascii": accept_non_ascii,
            "preserve_value_strings": preserve_value_strings,
            "validate_control_records": validate_control_records,
            "load_file_into_memory": load_file_into_memory,
            "array_type": array_type,
        }
        self.write_opts = {
            "ignore_missing_tpid": ignore_missing_tpid,
            "abuse_signpos": abuse_signpos,
            "keep_E": keep_E,
            "include_linenum": include_linenum,
            "skip_intzero": skip_intzero,
            "prefer_noexp": prefer_noexp,
            "standard_form_on_tie": standard_form_on_tie,
            "preserve_value_strings": preserve_value_strings,
            "accept_non_ascii": accept_non_ascii,
            "array_type": array_type,
        }
        # an alias, e.g. a layout version without changes, uses the
        # entry of the flavor it stands for; an unknown name raises the
        # TypeError of EndfParserPy (see get_recipe_dict) before the C++
        # module is imported, so that it is not taken for a flavor whose
        # module could not be compiled
        resolved_format = resolve_endf_flavor(endf_format)
        entry_name = cpp_module_basename(resolved_format)
        location = f"{_CPP_MODULE}.{entry_name}"
        # the functions of the flavor from its entry in the C++ module
        try:
            entry = _cpp_module_entry(entry_name)
            self._parse_endf = entry.parse_endf
            self._parse_endf_file = entry.parse_endf_file
            self._write_endf = entry.write_endf
            self._write_endf_file = entry.write_endf_file
        except ImportError as exc:
            if resolved_format != endf_format:
                flavor_info = (
                    f"`{endf_format}`, which stands for the flavor "
                    f"`{resolved_format}`"
                )
            else:
                flavor_info = f"`{endf_format}`"
            raise type(exc)(
                "Unable to import the cpp module responsible "
                + "for parsing and reading ENDF-6 files "
                + f"of the format {flavor_info} ({location}). "
                + "Probably the module could not be compiled "
                + "during package installation. Please use the "
                + "EndfParserPy class instead."
            ) from exc
        # The tape structure of the flavor, on the Python side only for the
        # default form of a material (_public_form) and the checks before
        # writing (check_material). It is not passed to the C++ module:
        # the options give no "tape_structure", so that the functions of
        # the entry of the flavor use the structure compiled into them
        # (see cpp_flavor_tape_rules), which agrees with the SEND records
        # of the compiled recipes.
        self.tape_structure = get_tape_structure(resolved_format)
        self._cpp_read_opts = self.read_opts
        self._cpp_write_opts = self.write_opts

    def parse(self, lines, exclude=None, include=None):
        """Parse ENDF-6 formatted data.

        Parameters
        ----------
        lines : Union[str, list[str]]
            The lines of text containing the ENDF-6 formatted data.
            This argument can be either a list of strings with each
            string storing a single line, or a string containing
            all ENDF-6 formatted data including linebreaks.
            A line of the list may end with its line ending
            (``"\\n"``, ``"\\r\\n"`` or ``"\\r"``), e.g. the lines
            returned by ``readlines()``.
            Each character stands for the byte with the same code
            (see :func:`parsefile`), so the strings must not contain
            characters above U+00FF, which raise an
            ``InvalidCharacterError`` naming their line and column.
        exclude : Union[None, tuple[Union[int, tuple[int, int]]]]
            See explanation of parameter ``exclude`` in
            :func:`parsefile` for details.
        include : Union[None, tuple[Union[int, tuple[int, int]]]]
            See explanation of parameter ``include`` in
            :func:`parsefile` for details.

        Returns
        -------
        Union[dict, list]
            See explanation in :func:`parsefile`.

        Mismatches tolerated by the options ``ignore_zero_mismatch``,
        ``ignore_number_mismatch`` and ``ignore_varspec_mismatch`` are
        reported in one
        :class:`~endf_parserpy.EndfToleratedMismatchWarning`
        at the end of the call (see :func:`parsefile`).
        """
        # an [MF, MT] pair may be a list, which the C++ module does not
        # find in the selection (see _normalize_section_selection)
        exclude, include = _normalize_section_selections(exclude, include)
        if isinstance(lines, list):
            lines = _join_lines(lines)
        # (the list is created before the call, see parsefile)
        tolerated = []
        result = self._parse_endf(
            lines, exclude, include, self._cpp_read_opts, tolerated
        )
        if tolerated:
            _warn_after_parse(tolerated, None)
        return self._public_form(result)

    def _parse_and_collect(self, lines, exclude=None, include=None):
        """Parse as :func:`parse` without issuing the warning about the
        tolerated mismatches; returns the result and the list of
        tolerated mismatches (see
        :class:`~endf_parserpy.utils.tolerated_mismatches.ToleratedMismatch`)
        with the lines counted in ``lines``."""
        # see parse
        exclude, include = _normalize_section_selections(exclude, include)
        if isinstance(lines, list):
            lines = _join_lines(lines)
        tolerated = []
        result = self._parse_endf(
            lines, exclude, include, self._cpp_read_opts, tolerated
        )
        return self._public_form(result), _tolerated_mismatches(tolerated)

    def _public_form(self, material):
        """The material returned by the C++ module (the list of its
        sections) in the form asked for (see ``material_form``)."""
        if self.material_form != "dict" and (
            self.material_form == "list" or self.tape_structure.material_form != "dict"
        ):
            return material
        # The dictionaries of the nested form are created with the cyclic
        # garbage collector paused, as the result is by the C++ module
        # (see cpp_gc_pause): otherwise their creation started a
        # collection that traverses all objects of the result, a few
        # percent of the time of a parse.
        if not gc.isenabled():
            return to_dict_form(material)
        gc.disable()
        try:
            return to_dict_form(material)
        finally:
            gc.enable()

    def _material_to_write(self, endf_dict):
        """Check a material before it is written (see check_material) and
        return it as given to the C++ module: a material in the nested form
        as a dictionary, whose keys label its sections, a material in the
        list form as a list."""
        if isinstance(endf_dict, EndfDict):
            endf_dict = endf_dict.unwrap()
        if is_list_form(endf_dict):
            endf_dict = [
                s.unwrap() if isinstance(s, EndfDict) else s for s in endf_dict
            ]
            check_material(endf_dict, self.tape_structure, True)
            return endf_dict
        check_nested_material(endf_dict)
        return endf_dict

    def parsefile(self, filename, exclude=None, include=None):
        """Parse ENDF-6 formatted data stored in a file.

        Parameters
        ----------
        filename : str
            Path to the ENDF-6 file. Every byte of the file becomes
            the character with the same code (Latin-1 encoding), on
            every platform, so that no file fails to decode and the
            columns of a line are byte positions. For instance, a
            byte 0x92 (an apostrophe in Windows-1252) in a text field
            is read as ``"\\x92"``.
        exclude : Union[None, tuple[Union[int, tuple[int, int]]]]
            MF/MT sections to exclude in the parsing process.
            Excluded sections will only be available as a list of strings.
            The default `None` indicates that nothing should be excluded.
            If a `tuple` is provided, integers in that tuple denote the
            `MF` sections to be excluded. In addition to integers,
            also tuples composed of two integers can be provided to
            indicate the `MF`/`MT` combinations that should be excluded.
            For instance, ``(3,)`` would exclude MF section 3 and
            ``(3, (2, 151))`` would exclude MF section 3 and additionally
            MF=2/MT=151.
            A list can be given instead of a tuple, also for a pair,
            e.g. ``[3, [2, 151]]``, and a single integer stands for
            a tuple with this MF number. Any other entry, e.g. a pair
            with one or three numbers or a string, raises a
            :exc:`ValueError` or :exc:`TypeError`.
            Useful to speed up the parsing process or to ensure
            a verbatim copy of data in a read/write sequence.
        include : Union[None, tuple[Union[int, tuple[int, int]]]]
            The MF/MT section to include in the parsing.
            All the other sections will be only present as a list of
            strings. This argument is only active if ``exclude=None``.
            The MF and MF/MT sections are specified exactly in the
            same way as for the ``exclude`` argument.

        Returns
        -------
        Union[dict, list]
            The material. In the nested form (``material_form="dict"``,
            the form of all flavors except ``gendf`` and ``gamendf``), a nested
            dictionary: the keys of the first level are
            MF numbers and of the second level MT numbers.
            The structure of the :class:`dict` stored under a specific
            `MF`/`MT` combination is determined by the
            corresponding ENDF recipe. In the list form
            (``material_form="list"``, the form of the ``gendf``
            flavor), the list of the sections in the order of the file,
            the tape head first (see :func:`~endf_parserpy.to_list_form`).

        Mismatches tolerated by the options ``ignore_zero_mismatch``,
        ``ignore_number_mismatch`` and ``ignore_varspec_mismatch`` are
        reported in one
        :class:`~endf_parserpy.EndfToleratedMismatchWarning`
        at the end of the call, which gives their number and lists them
        grouped by section, field and kind, each group with the line of
        the file of its first mismatch. The values found in these fields
        are not kept, so that writing the data gives the values expected
        by the recipe instead. The warning can be filtered with the
        :mod:`warnings` module.
        """
        # see parse
        exclude, include = _normalize_section_selections(exclude, include)
        # The list is created before the call: an object tracked by the
        # garbage collector created after it, when the collector runs
        # again (see cpp_gc_pause), would start a collection over the
        # objects of the result, so that nothing is created if no mismatch
        # was tolerated.
        tolerated = []
        result = self._parse_endf_file(
            str(filename), exclude, include, self._cpp_read_opts, tolerated
        )
        if tolerated:
            _warn_after_parse(tolerated, str(filename))
        return self._public_form(result)

    def write(self, endf_dict, exclude=None, include=None):
        """Convert data into the ENDF-6 format.

        All parameters are explained in the description of
        :func:`writefile`.

        Returns
        -------
        list[str]
            List of lines with the ENDF-6 formatted data.
        """
        # see parse
        exclude, include = _normalize_section_selections(exclude, include)
        endf_dict = self._material_to_write(endf_dict)
        cont = self._write_endf(endf_dict, exclude, include, self._cpp_write_opts)
        lines = cont.split("\n")
        if lines[-1] == "":
            lines.pop()
        return lines

    def writefile(
        self, filename, endf_dict, exclude=None, include=None, overwrite=False
    ):
        """Write data to an ENDF-6 file.

        Parameters
        ----------
        filename : str
            Path of the file to be created. Every character of the
            written text becomes the byte with the same code (Latin-1
            encoding), so that text read with :func:`parsefile` is
            written back unchanged. A text value with a character
            above U+00FF raises an ``InvalidCharacterError`` naming
            the variable.
        endf_dict : dict
            Nested dictionary with nuclear data. Keys of first level
            are MF numbers and the keys of second level MT numbers.
            The structure of the :class:`dict` stored under an MF/MT combination
            depends on the corresponding ENDF recipe.
            The value of an integer field may also be a :class:`float`
            with an integral value (e.g. ``5.0``), which is written as
            that integer, as by :class:`~endf_parserpy.EndfParserPy`
            without ``strict_datatypes``; another :class:`float` raises
            a :exc:`ValueError` and a value that is not a number a
            :exc:`TypeError`, both naming the variable.
        exclude : Union[None, tuple[Union[int, tuple[int, int]]]]
            A section will only be written to the file if
            not excluded. For an explanation of how to specify
            MF/MT sections to be excluded, see the ``exclude`` argument
            of :func:`parsefile`.
        include : Union[None, tuple[Union[int, tuple[int, int]]]]
            This argument is only considered if ``exclude=None``.
            If this argument is ``None``, all sections will be written
            to the file. Otherwise, only the indicated sections will
            be written to the file. For an explanation of how to
            define which sections to include, see the ``include`` argument
            of :func:`parsefile`.
        overwrite : bool
            Existing files will only be overwritten if this argument
            is ``True``, otherwise this function will abort.

        Notes
        -----
        If an error occurs, the file is neither created nor changed. The
        text is streamed into a temporary file next to the file, which
        then becomes the file (a new file) or whose content is copied
        into it (an existing file, which thus keeps its permissions,
        owner and links); a symbolic link is followed, as by
        :func:`open`.
        """
        # see parse
        exclude, include = _normalize_section_selections(exclude, include)
        endf_dict = self._material_to_write(endf_dict)
        if os.path.exists(filename) and not overwrite:
            raise FileExistsError(
                f"File `{filename}` already exists. "
                "Change overwrite option to True if you "
                "really want to overwrite this file."
            )
        _write_via_temporary_file(
            filename,
            lambda path: self._write_endf_file(
                path, endf_dict, exclude, include, self._cpp_write_opts
            ),
        )


def _join_lines(lines):
    """The lines of a list as one string for the C++ module, each line
    without its line ending (a final ``"\\n"``, ``"\\r\\n"`` or ``"\\r"``),
    as EndfParserPy reads the lines of a list (see _line_columns), e.g.
    those of ``readlines()``: otherwise a line ending in the list and the
    one added between the lines gave an empty line, a blank line for the
    module. An element without characters is a blank line."""
    return "\n".join(
        line[:-1] if line.endswith("\r") else line
        for line in (line[:-1] if line.endswith("\n") else line for line in lines)
    )


def _warn_after_parse(entries, source):
    """Issue the warning about the mismatches tolerated in a parse.

    The objects of the warning are created with the garbage collector
    paused, as the result of the parse is (see cpp_gc_pause): otherwise
    the first of them would start a collection over the objects of the
    result, which only the next allocation of the caller starts if there
    is no warning.
    """
    paused = gc.isenabled()
    if paused:
        gc.disable()
    try:
        warn_tolerated_mismatches(_tolerated_mismatches(entries), source=source)
    finally:
        if paused:
            gc.enable()


def _tolerated_mismatches(entries):
    """The ToleratedMismatch records of the tuples of the C++ module (see
    cpp_report_tolerated)."""
    mismatches = []
    for mat, mf, mt, fieldnum, in_body, exprstr, kind, line, expected, found in entries:
        if in_body:
            field = BODY_FIELD
        elif 0 <= fieldnum < len(FIELD_NAMES):
            field = FIELD_NAMES[fieldnum]
        else:
            field = "?"
        variable = field_variables(exprstr) if kind == "varspec" else None
        mismatches.append(
            ToleratedMismatch(mat, mf, mt, field, variable, kind, line, expected, found)
        )
    return mismatches
