.. _ENDF-6 formats manual: https://doi.org/10.2172/2007538

Reading & Writing ENDF-6
========================

A typical workflow with an ENDF-6 file
involves reading the data into a Python dictionary,
performing some actions on the data
and finally writing the modified data
to a new ENDF-6 file. On this page,
we explain how to read and write ENDF-6 data
along with some considerations to be heeded.

Reading an ENDF-6 file
------------------------

An ENDF-6 file can be read with the :func:`~endf_parserpy.EndfParserPy.parsefile()`
method of the :class:`~endf_parserpy.EndfParserPy` class:

.. code:: Python

   from endf_parserpy import EndfParserPy
   parser = EndfParserPy()
   endf_dict = parser.parsefile('input.endf')


The variable ``endf_dict`` is a dictionary (:class:`dict`) in which
all quantities are associated with the symbol names
described in the `ENDF-6 formats manual`_.
The data organization within this dictionary is determined by
:ref:`ENDF-6 recipes <endf6_recipe_sec>`.
An :class:`~endf_parserpy.EndfDict` object,
instantiated by
``view_dict = EndfDict(endf_dict)``, can facilitate
:ref:`data navigation <data_navigation>`.

The parsing process can be influenced by using additional
arguments in the instantiation of the
:class:`~endf_parserpy.EndfParserPy` class.
The default choices of these arguments are forgiving so that
even ENDF-6 files that do not strictly comply with the ENDF-6
format can be read without failure. For the purpose of
:ref:`format validation <format_validation_sec>`, one would
adopt parameters to enforce strict compliance with the ENDF-6 format.

An argument that is relevant for reading is ``accept_spaces``
whose default is ``True``; the other arguments relevant for reading
are described below and in the documentation of the
:class:`~endf_parserpy.EndfParserPy` class. With this default, numbers with spaces inserted
will be accepted, such as ``1.234 +3``. However, even ENDF-6 files
with some numbers leaking into neighboring fields may be successfully
read then, but with nonsensical values. Because this issue can be easily
missed by the user, it may be a good idea to enforce failure in such a
situation by adopting the following initialization:

.. code:: Python

   parser = EndfParserPy(accept_spaces=False)

Similarly, the argument ``accept_d_exponent`` (default ``True``)
controls whether numbers with a Fortran double-precision exponent,
such as ``5.438673D-4``, are accepted. They do not conform to the
ENDF-6 format but occur in some evaluated data files. When such data
are written again, the ``D`` character is never emitted: the numbers
are output in the usual ENDF-6 notation, e.g. ``5.438673-4`` (or
``5.43867e-4`` with ``keep_E=True``, as the ``e`` takes one of the
eleven character slots), unless
``preserve_value_strings=True`` is used, in which case the original
strings are written verbatim.

An integer field, i.e. the MAT, MF and MT numbers, the integer fields
of CONT, HEAD, TAB1, TAB2 and LIST records, the interpolation tables
(NBT and INT) of TAB1 and TAB2 records and the fields of INTG
records, must be blank (read as zero) or hold an integer with an
optional sign, preceded and followed by blanks only, e.g. ``12``,
``-3`` or ``+7``; a float form such as ``4.0`` or ``4.000000+0`` is
not an integer. The value must be within the range of a 32-bit
signed integer (-2147483648 to 2147483647). In integer and float
fields, blanks are the only whitespace accepted: both parsers reject
a tab or other whitespace, an underscore between digits (e.g. ``1_0``)
and characters outside printable ASCII, although Python's ``int()``
and ``float()`` accept them.

A float field may also hold a non-finite value, ``NaN``, ``Inf`` or
``Infinity`` with an optional sign and in any case (e.g. ``nan``,
``-inf``), which the writer emits for non-finite values. These are
accepted by default and rejected with ``accept_nan_inf=False``, as
for :ref:`format validation <format_validation_sec>`. Hexadecimal
numbers (e.g. ``0x10``) and ``NaN`` with a payload (e.g. ``nan(1)``)
are rejected by both parsers.

An ENDF-6 file begins with the tape head (TPID), a TEXT record
``[NTAPE, 0, 0 / HL]``. Both parsers, and the tape index used by
:class:`~endf_parserpy.EndfFile`, treat the first non-blank line as
the tape head if its MF and MT numbers are 0 (or blank) and its MAT
number, the tape number NTAPE, is not negative. As the format does not
prescribe a value for the tape number, files use blank, 1 or other
numbers there; the tape number and the text are not checked otherwise.
A first line with MAT=-1 (a TEND record) or with other MF/MT numbers
is not a tape head: this is an error unless ``ignore_missing_tpid=True``
is given, with which the line is read as the first record of the data.
As in every other line, the MAT, MF and MT fields must be blank or hold
an integer.


When only one part of the ENDF-6 file is relevant to the user,
the :func:`~endf_parserpy.EndfParserPy.parsefile()` method
can be instructed to only parse
this part for greater speed. For instance, if you are only interested
in MT sections within MF=3,4,5 sections, you can use:

.. code:: Python

   endf_dict = parser.parsefile('input.endf', include=[3, 4, 5])

In the resulting dictionary, only the subdictionaries associated
with the included MF numbers contain keys named according to
symbol names as described in the ENDF-6 manual.
The objects associated with the other MF numbers are lists of
strings with the raw content of the ENDF-6 file, e.g.
``type(endf_dict[6][2]) == list``. Instead of ``include``, you can
also use the ``exclude`` argument, e.g.

.. code:: Python

   endf_dict = parser.parsefile('input.endf', exclude=[3, 4, 5])

to parse everything except MF=3,4,5. Both inclusion and exclusion
can be performed more fine-grained at the level of MT sections.
For example, to include everything of MF=6 and only MT=1 from MF=3,
specify ``include=[6, [3, 1]]``. The MF/MT pair can be given as a
list or a tuple, e.g. ``include=[6, (3, 1)]``, in both parsers.

With ``include``, the whole file is still read and the raw lines of
all other sections are built. To parse a few sections of a large
file, an :class:`~endf_parserpy.EndfFile` with its method
:meth:`~endf_parserpy.tape.MaterialView.get_sections` is faster, as it
reads only the selected sections (see
:ref:`the guide on multi-material files <multimaterial_selective_parsing_sec>`).

If one wants to check which MF/MT sections have been parsed,
one can utilize the
:func:`~endf_parserpy.list_parsed_sections` and
:func:`~endf_parserpy.list_unparsed_sections` function,
respectively:

.. code:: Python

   from endf_parserpy import list_parsed_sections
   from endf_parserpy import list_unparsed_sections
   list_parsed_sections(endf_dict)
   list_unparsed_sections(endf_dict)

.. _encoding_subsec:

Characters and bytes
--------------------

The ENDF-6 format restricts the content of lines to printable ASCII
characters, but some files contain other bytes, e.g. a Windows-1252
apostrophe (byte 0x92) or a UTF-8 encoded character (several bytes)
in the descriptive text of MF1/MT451.
Both :class:`~endf_parserpy.EndfParserPy` and
:class:`~endf_parserpy.EndfParserCpp` map every byte of a file to the
Python character with the same code and back, i.e. they use the
Latin-1 (ISO 8859-1) encoding, on every operating system. Therefore,
no file fails to decode, the columns of a line are always byte
positions, and reading and writing a file reproduces its bytes.
For instance, the byte 0x92 appears as the character ``"\x92"`` in a
text field, and the UTF-8 encoded apostrophe ``’`` (three bytes) as
the three characters ``"â\x80\x99"``; such a character occupies three
columns of a line, so that the following columns are shifted. Both
parsers reject a line whose MAT/MF/MT columns are shifted in this way,
and an error message ends with a hint if the line is longer than 80
columns. In error messages, characters outside printable ASCII are
shown as escapes, e.g. ``\x92`` or ``\t``.
To obtain the text intended by the author of a file, the string can
be converted, e.g. ``text.encode("latin-1").decode("cp1252")`` or
``text.encode("latin-1").decode("utf-8")``.

Strings passed to the ``parse`` method and text values to be written
must consist of characters up to U+00FF, which correspond to a single
byte. Other characters, e.g. ``’`` (U+2019), raise an
``InvalidCharacterError`` (from
``endf_parserpy.interpreter.custom_exceptions``) that names the
position of the character in the input or the variable whose value
contains it. To parse the content of a file, read it with
``parsefile`` or decode it with the Latin-1 encoding.

Characters outside printable ASCII (codes 32 to 126), i.e. control
characters such as TAB and all bytes from 128 to 255, are accepted
by default. With the argument ``accept_non_ascii=False`` (also used by
``endf-cli validate``), reading raises an ``InvalidCharacterError`` at
the first such character, naming its line, column, MAT/MF/MT and byte
value, e.g. ``byte 0x92 (likely a Windows-1252 character)``, and
writing raises an ``InvalidCharacterError`` if a text value contains
such a character:

.. code:: Python

   parser = EndfParserPy(accept_non_ascii=False)


.. _writing_endf_file_subsec:

Writing an ENDF-6 file
----------------------

Writing an ENDF-6 file is as simple as reading one.
Assume that the dictionary ``endf_dict`` is of appropriate
structure, e.g., as returned by the
:func:`~endf_parserpy.EndfParserPy.parsefile` method.
The following code snippet demonstrates writing:

.. code:: Python

   from endf_parserpy import EndfParserPy
   parser = EndfParserPy()
   parser.writefile('output.endf', endf_dict)

Also the :func:`~endf_parserpy.EndfParserPy.writefile`
method supports the
``include`` and ``exclude`` argument. If the
``include`` argument is provided, only included
MF/MT sections will be written to the file.
Similarly, if ``exclude`` is provided, only all
non-excluded sections will be written.

If data in the ``endf_dict`` dictionary
have been added or deleted, it is important to
update the directory listing in MF1/MT451 first
before writing to an ENDF-6 file (see :endf6manshort:`60`).
This can be achieved with the
:func:`~endf_parserpy.update_directory` function.

.. code:: Python

   from endf_parserpy import update_directory
   update_directory(endf_dict, parser)

.. note::

   Don't use the ``include`` and ``exclude`` argument
   of the :func:`~endf_parserpy.EndfParserPy.writefile` method
   if it is important that the ENDF directory in MF1/MT451 is in sync with
   the file. Rather remove the sections manually before the
   invocation of :func:`~endf_parserpy.update_directory`.


Finally, we want to discuss how to control the **output precision**
of numerical data. The ENDF-6 format only provides eleven
character slots for the representation of numbers,
limiting the achievable precision. By default, numbers are written
in a specific floating point notation that appears to be commonly adopted
by nuclear data library projects. This notation is of the form
``␣1.234567+8``, with the first character slot being reserved
for a potential minus sign and skipping the ``e``, which would
usually be included to indicate the start of the exponent.

If more output precision is required, several options are available
to tweak the output format, which can be passed as arguments
to the constructor of the :class:`~endf_parserpy.EndfParserPy` class.
With ``abuse_signpos=True``, positive numbers
are allowed to consume the first character slot usually
reserved for the sign.
The argument ``prefer_noexp=True`` will switch to a decimal
notation (i.e. without exponent) if the number can be
represented with more significant digits. The writer
reads both notations back and keeps the one closer to the
number; if both are equally close, e.g. both exact, it uses
the decimal notation, so that ``␣3.007000+3`` becomes ``3007``.
The choice
``skip_intzero=True`` will skip the zero of a number
in decimal notation if the integer part is zero, e.g.,
``0.1234`` will become ``.1234``, giving in some situations
one extra digit of precision.
Therefore, for maximal output precision (and ugly display)
initialize the :class:`~endf_parserpy.EndfParserPy` instance like this:

.. code::

   parser = EndfParserPy(abuse_signpos=True, prefer_noexp=True, skip_intzero=True)

These options also change the text of numbers that the
standard form ``␣1.234567+8`` already represents exactly, e.g.
``␣3.007000+3`` becomes ``3007`` with ``prefer_noexp=True`` and
``3.0070000+3`` with ``abuse_signpos=True``. With
``standard_form_on_tie=True`` in addition, the special forms of
``prefer_noexp``, ``abuse_signpos`` and ``skip_intzero`` are only used
where they represent a number more closely than the standard form,
i.e. the form written with these three options ``False``. The writer
compares the number written with the options as given and the standard
form after reading both back, and writes the standard form if it is at
least as close:

.. code::

   parser = EndfParserPy(
       abuse_signpos=True,
       prefer_noexp=True,
       skip_intzero=True,
       standard_form_on_tie=True,
   )

With this parser, ``3007.0`` is written as ``␣3.007000+3``,
``13.7740142`` as ``13.7740142`` (decimal notation, as the standard form
``␣1.377401+1`` is not exact), ``1.0621998e-5`` as ``1.0621998-5`` (sign
column) and ``0.0010184826`` as ``.0010184826`` (without the integer
zero). With ``abuse_signpos=True`` and ``standard_form_on_tie=True``
only, the first column is used only for positive numbers that need the
eighth digit, e.g. ``1062199.8`` becomes ``1.0621998+6``, whereas
``3007.0`` stays ``␣3.007000+3``. Without any of the three options,
``standard_form_on_tie`` has no effect. The option ``keep_E`` is
respected by both forms.

The same options are accepted by :class:`~endf_parserpy.EndfParserCpp`,
which writes the same characters, and by ``endf-cli``
(e.g. ``--standard_form_on_tie``).
See :ref:`Perfect precision control <guide_perfect_precision>` for what
these options preserve when the ENDF/B libraries are read and written.


If you want to increase compatibility with programming
languages different from Fortran that don't accept the omission
of the ``e`` character in the scientific notation of a number,
include the argument ``keep_E=True``.

Finally, if you want to ensure that you haven't
lost (too much) precision, you can make use of the
:func:`~endf_parserpy.compare_objects` function.
Just read the output file again, and compare it with
the original ``endf_dict``:


.. code:: Python

   from endf_parserpy import compare_objects

   test_dict = parser.parsefile('output.endf')
   compare_objects(endf_dict, test_dict, atol=1e-6, rtol=1e-6, fail_on_diff=False)

The function returns ``True`` if the two dictionaries agree within the
given tolerances. Otherwise, it prints the differences and returns
``False``; pass a list as ``diff_log`` to collect the messages as
well.
