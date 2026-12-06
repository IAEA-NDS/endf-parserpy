.. _command_line_interface:

Command Line Interface
======================

.. note::

   The command line interface is in an early development
   stage and the specific interface may be subject to change
   in the future. However, as it is deemed useful enough in its
   current form, it's been included in the released package.


Advanced operations on ENDF files can be implemented as a Python
script, which is explained in other sections of this guide.
However, common operations, such as retrieving specific data
or the validation of ENDF files, may be performed more
conveniently on the command line. After the installation of
``endf-parserpy``, the command line interface can be
accessed by invoking ``endf-cli`` with various parameters.

.. tip::

   A complete, narrated end-to-end workflow that touches every
   ``endf-cli`` subcommand is provided as the runnable bash script
   ``examples/example-004-cli-workflow.sh`` in the source repository.

Help on the basic use of ``endf-cli`` can be directly
obtained on the command line by executing

.. code-block:: bash

   $ endf-cli --help

which yields

.. code-block:: text

   usage: endf-cli [-h]
                   {compare,convert,validate,replace,show,list-materials,update-directory,insert-text,insert-material,remove-material,explain,match}
                   ...

   Command-line interface to ENDF files

   positional arguments:
     {compare,convert,validate,replace,show,list-materials,update-directory,insert-text,insert-material,remove-material,explain,match}

   options:
     -h, --help            show this help message and exit


Basic help on subcommands, such as ``compare``, can also be obtained on the command line:

.. code-block:: bash

   endf-cli compare --help

However, the returned information is mostly useful
as a reminder of the syntax of the arguments.
Many parameters are related to the initialization
of the :class:`~endf_parserpy.EndfParserPy` class
and their meaning can be understood by consulting
the associated :ref:`help page <endf_parser_class>`.

Brief explanations of the various functionalities of the
command line interface are given in the following sections.


.. _cli_multimaterial:

Working with multi-material files
---------------------------------

An ENDF file (a *tape*) may contain more than one material. Every
``endf-cli`` subcommand handles such :ref:`multi-material files
<multimaterial_files_sec>` transparently. To list the materials on a
tape, run

.. code-block:: bash

   endf-cli list-materials <endf-file>

which prints a header line with the number of materials and then one
line per material, with its tape position, MAT number, ZA and AWR, e.g.
for a tape with Cu-63 and Zn-64:

.. code-block:: text

   tape.endf: 2 materials
     #0  MAT=2925  ZA=29063  AWR=62.389
     #1  MAT=3025  ZA=30064  AWR=63.38

Subcommands that take an :ref:`EndfPath <endf_path_class>` (``show``,
``explain``, ``replace``) accept a *material-qualified* path on a
multi-material tape. Such a path is an ordinary EndfPath prefixed with a
**material selector** and a ``/``. The selector always contains a ``#``
and is the first component of the path:

* ``#k`` selects the material at tape position ``k`` (zero-based), e.g.
  ``#0/3/2/AWR``;
* ``MAT#k`` selects the ``k``-th material carrying that MAT number, e.g.
  ``9237#1/3/2`` (useful for PENDF tapes that repeat a MAT number once
  per temperature). Use ``#0`` for the first — and, on an ordinary tape,
  only — material with that MAT number, e.g. ``2925#0/3/2``.

A bare MAT number *without* a ``#`` is **not** a selector: in a path,
``2925/3/2`` is an ordinary EndfPath (MF=2925/MT=3/...), because the
leading segment of a path is otherwise indistinguishable from an MF
number. Write ``2925#0/3/2`` to select by MAT number.

On a file that holds a single material the selector may be omitted, so
the plain paths described in the following sections keep working
unchanged. On a multi-material tape a selector-less path is rejected
with a listing of the available materials, so you can pick one.

A section of a material can also be selected by the occurrence of its
label or by its position (see :ref:`sections of a material
<endf_path_sections>`), which matters for tapes that repeat a label in
a material, as GENDF tapes do:

* ``3/102#2/IZAM`` (or ``#0/3/102#2/IZAM``) is the field ``IZAM`` of the
  third MF3/MT102 section;
* ``#0/#2`` is the section at position 2 of the first material; the
  tape head is not counted.

The first component of a path tells a material selector from a section
selector: ``MAT#k`` is always a material selector, and so is ``#k`` when
it stands alone or is followed by an MF number or by another ``#``. A
``#k`` followed by a field name, as in ``#2/IZAM``, is the section at
position ``k`` of a single-material file. So ``#2`` alone is the third
material, and the third section of a single material is ``#0/#2``.
``show`` lists a label that occurs several times as ``MF/MT#k``.

A GENDF tape needs the option ``--endf_format gendf``, also for these
paths, e.g.

.. code-block:: bash

   endf-cli show --endf_format gendf 3/102#2/IZAM am241_nuclide_production.gendf

which prints ``952422.0`` for the file ``am241_nuclide_production.gendf``
in ``tests/testdata/gendf`` of the source repository. Without the
option, the tape is read as ENDF-6, which does not allow a label to
occur twice in a material, and the command fails.


.. _cli_parse_errors:

Files that cannot be parsed
---------------------------

If a subcommand cannot parse a file, it prints on the standard error
which section failed, the line of the file at which the section starts
and the message of the parser, with the line it is about, and stops
with an exit code other than ``0``, e.g. for a blank line in MF3/MT1:

.. code-block:: text

   $ endf-cli show 3/1/AWR file.endf
   cannot access #0/3/1/AWR: MF=3/MT=1 of the material at position 0 failed to parse
   The section starts at line 604 of the file.
   Blank line detected: remove it, or use the option --ignore_blank_lines to skip blank lines
   Template: [ MAT , 3 , MT / QM , QI , 0 , LR , NR , NP / E / xs ] TAB1 ( xstable )
   Line 609: ""

If the file can be parsed with an option, as here, the message names
it. The exit code is ``1``, except for ``compare`` and ``match``, which
exit with ``2`` (see their sections). ``validate`` gives the same
message in its report on the standard output. For most errors, the
message of the Python parser (``--no-cpp``) lists the records it has
read up to the failure, each with its template and its first line, and
ends with the error; for a malformed number in the body of a TAB1
record, e.g., the list ends with the first line of the TAB1 record,
and the error does not name the line with the number. For a blank
line, the Python parser gives only the hint, with the number of the
line. ``explain`` gives the message of the Python parser, also without
``--no-cpp``. A file
that cannot be read at all, e.g. a missing file or a tape that ends in
the middle of a material, is reported in the same way (``show: cannot
read file.endf: ...``).


Comparing
---------

:ref:`Comparisons between ENDF files <guide_file_comparison>` can be performed by invoking

.. code-block:: bash

   endf-cli compare <endf-file1> <endf-file2>

You can also supply the arguments ``--atol`` and ``--rtol`` for specifying the
absolute and relative numerical tolerances, respectively, for the comparison of
:class:`float` numbers, e.g.

.. code-block:: bash

   endf-cli compare --atol 1e-10 --rtol 1e-6 file1.endf file2.endf

When the files are :ref:`multi-material tapes <cli_multimaterial>`, their
materials are paired by MAT number before being compared (a repeated MAT
number is paired by order of appearance, so the ``k``-th occurrence in
one file is matched with the ``k``-th in the other). Each pair is then
compared field by field, and any material that has no counterpart in the
other file is reported as unpaired.

The sections of two paired materials are paired by their label and its
occurrence, the ``k``-th section MF/MT of one material with the ``k``-th
of the other; this matters for tapes that repeat a label in a material,
as GENDF tapes do. For such a label, the reported paths carry the
occurrence, e.g. ``Value mismatch at /3/102#1/IZAM (952420.0 vs
952421.0)``, and a section without a partner is reported as ``unpaired:
section 3/102#2 only in <file>``. If the paired sections are in a
different order, as a free-order tape structure allows, one line
``section order differs: <file1> has 1/451, 23/501, ...; <file2> has
...`` reports it, and it counts as a difference.

The exit code follows the ``diff`` convention: ``0`` if the files are
equal, ``1`` if they differ, and ``2`` if a file cannot be read or
:ref:`parsed <cli_parse_errors>`.


Validating
----------

For :ref:`validating the structural correctness of ENDF files <format_validation_sec>`, run

.. code-block:: bash

   endf-cli validate <endf-file1> <endf-file2> ...

The usual wildcards can be used for filenames, e.g. ``endf-cli validate *.endf``.
By default, syntactically valid files need to obey the format description provided
in the `ENDF-6 formats manual <https://doi.org/10.2172/2007538>`_, with some allowed
extensions for a proper parsing of some JENDL files. However,  this default
can be overriden by providing a specific ENDF format flavor as
``--endf_format`` argument. For example, for strict adherence to the ENDF-6 format,
run

.. code-block:: bash

   endf-cli validate --endf_format endf6 <endf-file1> ...

The available format flavors are ``endf6-ext`` (default), ``endf6``, ``pendf``,
``jendl``, ``errorr``, ``gendf`` and ``gamendf``, and the :ref:`layout versions <layout_versions_sec>`
``endf6-ext@0.19`` and ``endf6@0.19``.
``endf-cli validate`` checks the framing records by the tape structure
of the flavor, e.g. that of GENDF tapes with ``--endf_format gendf``
(no SEND record after MF1/MT451, a FEND record after MF1 only, the
sections in any order); see :doc:`GENDF files <gendf_files>`.

Unlike the other subcommands, ``endf-cli validate`` applies strict defaults to the
parsing-leniency flags out of the box. Specifically, ``ignore_number_mismatch``,
``ignore_zero_mismatch``, ``ignore_varspec_mismatch``, ``accept_spaces``,
``ignore_blank_lines``, ``ignore_send_records``, ``ignore_missing_tpid``,
``accept_nan_inf``, ``accept_d_exponent``, and ``accept_non_ascii`` all
default to ``False`` for
``validate``. Run
``endf-cli validate --help`` to see the per-flag defaults. Each flag can still be
relaxed individually on the command line, e.g.

.. code-block:: bash

   endf-cli validate --accept_spaces --ignore_blank_lines file.endf

With the strict defaults, a value that differs from the recipe, e.g. a
value other than zero in a field given as ``0`` in the recipe, makes the
file fail. With ``--ignore_zero_mismatch``, ``--ignore_varspec_mismatch``
or ``--ignore_number_mismatch``, such mismatches are tolerated (see
:ref:`tolerated_mismatches_sec`): the file passes, and the report lists
them under the name of the file, with the numbers of each kind and up to
ten groups (by section, field and kind), each with the number of its
mismatches and the first one (the line of the file, the expected and the
found value). In the summary, the verdict of the file gives their
number, e.g.

.. code-block:: text

   ================================================================================
     Validation of n-005_B_011.endf passed with mismatches tolerated by the options:

   18 field mismatches tolerated (zero: 18 (ignore_zero_mismatch)), in 18 groups; the values found are not kept, writing the data gives the expected values:
     MAT 528 MF3/MT1 L2: 1 zero mismatch, e.g. line 290: expected 0, found 99
     MAT 528 MF3/MT16 L2: 1 zero mismatch, e.g. line 1974: expected 0, found 99
     ...
     ... and 8 more groups

   ========== VALIDATION SUMMARY ==========
   ok (18 tolerated mismatches) - n-005_B_011.endf

The return code is that of a file that passes. The other subcommands,
whose defaults tolerate these mismatches, print the same summary once
per file on the standard error after their output, e.g. for ``show``
the mismatches of the sections it has parsed.

The sections of a file are parsed one by one, so that ``validate`` also
handles files with several materials. In addition, the framing records
of the whole file are checked once: every section must end with a SEND
record ``[MAT, MF, 0]`` with the MAT and MF numbers of the section,
every MF of a material with a FEND record ``[MAT, 0, 0]``, every
material with a MEND record ``[0, 0, 0]``, and the file with a TEND
record ``[-1, 0, 0]``, after which only blank lines may follow. The
sections of a material must be in ascending order of MF, and of MT
within an MF (so that a section does not occur twice), and an MF ends
with its FEND record. The MAT/MF/MT fields of these records must be
blank or hold an integer, and their columns 1-66 must be zero or blank.
The sequence numbers (columns 76-80) are not checked. The flags
``ignore_send_records``, ``ignore_blank_lines``, ``ignore_missing_tpid``
and ``accept_non_ascii`` relax this check as they relax the parsing.
With ``ignore_send_records``, the position and the MAT/MF numbers of
the SEND, FEND, MEND and TEND records are not checked (they may also be
missing or additional) and the sections after a TEND record are
validated as well, while the content of these records and the order of
the sections are still checked; a material then ends where the MAT
number changes. A problem is reported with
the line of the file at which it is found, e.g.

.. code-block:: text

   framing records (SEND/FEND/MEND/TEND):
   line 603: expected a section of MF=1 of MAT 2925 or the FEND record (MAT/MF/MT 2925/0/0), found a FEND record (MAT/MF/MT 2926/0/0)

With the C++ parser, the strict defaults of the flags that relax the
check of the framing records (``ignore_send_records``,
``ignore_blank_lines``, ``ignore_missing_tpid``, ``accept_non_ascii``,
``accept_spaces`` and ``accept_d_exponent``) and a flavor with the tape
structure of ENDF-6 (all flavors except ``gendf`` and ``gamendf``), ``validate`` first
parses each file once as a whole, which checks the framing records as
strictly. A file of one material that parses without a tolerated mismatch
passes without the steps above; any other file is validated by them, so
that the report is the same.


By default, the faster C++ parser (:class:`~endf_parserpy.EndfParserCpp`) is used,
which yields less detailed logging output in case of failure. For easier debugging,
you may want to use the ``--no-cpp`` argument, forcing the usage of the Python parser.
Then, also the ``--loglevel`` argument is useful to control the detail of logging output
(higher numbers producing less output). Here is an example invocation:

.. code-block:: bash

   endf-cli validate --no-cpp --loglevel 30 file.endf


Replacing/Inserting
-------------------

:ref:`Replacing/Inserting an MF/MT section <including_mfmt_sec>` from another
ENDF file is also possible on the command line. The syntax is as follows:

.. code-block:: bash

   endf-cli replace <EndfPath> <source-file> <target-file>


The information in the ``<source-file>`` ENDF file at the location
indicated by the :ref:`<EndfPath> <endf_path_class>`
is inserted (or replaced if already there) in the ``<target-file>`` ENDF file.
For instance, inserting MF1/MT451 of one ENDF file into another
one can be done by

.. code-block:: bash

   endf-cli replace /1/451 source.endf target.endf

The copied sections keep the MAT number of their records, so a section,
an MF or a whole material can only be copied between materials with the
same MAT number; otherwise ``replace`` stops with an error message and
exit code 1, and the target file is left unchanged. A field within a
section, which is copied into the section of the target, can also be
copied between materials with different MAT numbers.


Replacing content can also be done on a more fine-grained level. As an
advanced example, a specific spin group in MF2/MT151 of a file with
resonance parameters in the R-matrix limited format (LRF=7), such as
``n-017_Cl_035.endf`` of ENDF/B-VIII.1, can be replaced by

.. code-block:: bash

   endf-cli replace 2/151/isotope/1/range/1/j_group/1 source.endf target.endf

During this fine-grained replacement, the :ref:`original string representation
of float numbers is preserved <guide_perfect_precision>`.
By default, a backup of the original file will be created with ending ``.bak``.
If you want to skip the creation of a backup file, supply the ``-n`` argument.

The path may also address coarser units than a single section. An
``MF`` path replaces a whole MF file (every MT section it contains), and
a material-only path replaces an entire material:

.. code-block:: bash

   endf-cli replace /3 source.endf target.endf      # whole MF3 file
   endf-cli replace '#0' source.endf target.endf    # whole material #0

In both cases the addressed unit of the target is made equal to the
source's: target sections the source does not have are removed. If a
label occurs several times in the source or in the target (as on a
GENDF tape), the sections of the source are copied in their order in
place of those of the target; a single occurrence is replaced by its
path, e.g. ``endf-cli replace 3/102#1 source.gendf target.gendf``.

When the source or target is a :ref:`multi-material tape
<cli_multimaterial>`, prefix the path with a material selector, e.g.
``endf-cli replace '#0/1/451' source.endf target.endf``. By default the
given path is applied to *both* the source and the target, so this form
expects a material at position 0 in each file. When the location in the
source differs from the location in the target -- most commonly when
copying from a single-material reference file into one material of a
tape -- give the source location explicitly with ``--source-path``:

.. code-block:: bash

   endf-cli replace '#1/3/2/AWR' --source-path 3/2/AWR reference.endf tape.endf

Here ``3/2/AWR`` is read from the single-material ``reference.endf`` and
written into material ``#1`` of ``tape.endf``. The source and target
paths must address the same kind of object (both a field, both a
section, both a whole MF file or both a whole material).

.. note::

   Be aware that the directory in MF1/MT451 is not updated during
   an insertion/replacement procedure. :ref:`See below <updating_directory_cli>`
   how to update it to be in sync with the content of the file.


Inserting a material into a tape
--------------------------------

Whereas ``replace`` edits material(s) that already exist, the
``insert-material`` subcommand adds a whole *new* material from one file into a
:ref:`tape <cli_multimaterial>`:

.. code-block:: bash

   endf-cli insert-material --source-path <selector> <source-file> <target-file>

The ``--source-path`` argument is a :ref:`material selector
<cli_multimaterial>` (``#k`` or ``MAT#k``) picking the material to take
from ``<source-file>``; it is mandatory. By default the material is
appended at the end of the target tape. To place it at a specific
position, give ``--after`` with a material selector of the target -- the
new material is inserted right after it:

.. code-block:: bash

   # append the sole material of a single-material file to a tape
   endf-cli insert-material --source-path '#0' material.endf tape.endf

   # insert the 2nd material of one tape right after material #0 of another
   endf-cli insert-material --after '#0' --source-path '#1' source_tape.endf tape.endf

As with ``replace``, a backup of the target is created with suffix
``.bak`` unless the ``-n`` argument is supplied. To add or overwrite an
individual section or a whole MF file rather than a whole material, use
``replace``.


Removing a material from a tape
-------------------------------

The ``remove-material`` subcommand drops a material from a
:ref:`tape <cli_multimaterial>`:

.. code-block:: bash

   endf-cli remove-material <selector> <endf-file> ...

The ``<selector>`` is a :ref:`material selector <cli_multimaterial>`
(``#k`` or ``MAT#k``; a bare MAT number is not accepted here)
identifying the material to remove. Several files
may be given, and the material is removed from each. Removing the only
material of a file leaves a valid, empty tape. A backup with suffix
``.bak`` is created unless ``-n`` is supplied.


Showing information
-------------------

The content of an ENDF file can be browsed similar to a file system
via the ``show`` command:

.. code-block:: bash

   endf-cli show <EndfPath> <endf-file>

This command will produce a listing of variables and
their values that can be found under the specified
:ref:`<EndfPath> <endf_path_class>`.
For instance, to list the energy mesh for the total cross section (MF3/MT1),
execute

.. code-block:: bash

   endf-cli show /3/1/xstable/E file.endf

Or if you just want to know the sections (MF/MT pairs) available in a
file, run

.. code-block:: bash

   endf-cli show / file.endf

Based on the output, you can then interactively explore the file content.
For example, if you see that MF3 is available, you can list the MT
numbers within:

.. code-block:: bash

   endf-cli show /3/ file.endf

On a :ref:`multi-material tape <cli_multimaterial>`, prefix the path with
a material selector, e.g. ``endf-cli show '#0/3/1' file.endf``; a bare
``#0`` lists every section of that material.


.. _updating_directory_cli:

Updating the MF1/MT451 directory
--------------------------------

The directory listing in MF1/MT451 of an ENDF file (see :endf6manshort:`60`)
can be updated to be in sync with the file content
by running

.. code-block:: bash

   endf-cli update-directory <endf-file>

If you want to suppress the creation of a backup file
(with suffix ``.bak``), also pass the ``-n`` argument:

.. code-block:: bash

   endf-cli update-directory -n <endf-file>


Inserting free-form text
------------------------

Free-form text can be added to the descriptive
text in MF1/MT451 with the ``insert-text``
subcommand. Here is an example of how it can be used
on Linux and MacOS:

.. code-block:: bash

   endf-cli insert-text -l 0 file.endf <<EOF
   Text inserted at the beginning
   EOF

The text provided via standard input is inserted
after the line indicated via the ``-l`` argument.
Supply the ``-n`` switch if you want to suppress the
creation of a backup file.

On a :ref:`multi-material tape <cli_multimaterial>` the material whose
description is to be modified must be selected with the ``-m`` argument,
e.g. ``-m '#0'``, ``-m 2925`` or ``-m '9237#1'``. On a single-material
file the ``-m`` argument may be omitted.


Converting between ENDF and JSON
--------------------------------

:ref:`Converting between the ENDF and JSON format <guide_format_translation>`
can be accomplished with the ``convert`` subcommand.
To convert an ENDF file to JSON, run

.. code-block:: bash

   endf-cli convert --to json <source-endf-file> <target-json-file>

For the opposite direction to convert a JSON file to ENDF, use the command

.. code-block:: bash

   endf-cli convert --to endf <source-json-file> <target-endf-file>


A single-material file is converted to a JSON *object*, whereas a
:ref:`multi-material tape <cli_multimaterial>` is converted to a JSON
*array* with one object per material. The opposite direction recognises
the two cases by the type of the top-level JSON value, so a tape
round-trips through JSON without any extra arguments.

These commands will fail if the target file already exists.
You may want to consider the additional argument ``--array_type=list``,
which will produce a more compact JSON representation. The precise
meaning of this option is explained in :ref:`this section <arrays_as_list_sec>`.
Please note that if you've converted an ENDF file to JSON using this option,
you'll need to use the same option to convert the resulting file back
to the ENDF format. Otherwise, the conversion process will fail.


Explaining symbol names
-----------------------

An experimental (and very incomplete feature) is the
display of explanations of symbol names, which can be
found in an ENDF file. For instance, assume that
you have displayed the content of the MF3/MT1 section
via ``endf-cli show 3/1 file.endf`` and are interested
in the meaning of the ``QM`` variable. You can run

.. code-block:: bash

   endf-cli explain 3/1/QM file.endf

This command will display the description on standard output.
Again, this feature is very incomplete and won't return information
for most symbol names existing in an ENDF file yet.


Matching ENDF files
-------------------

ENDF files can be matched according to values of variables
stored within them. The syntax is as follows:

.. code-block:: bash

   endf-cli match --query <MATCH-EXPR> <endf-file1> ...

This command will list all ENDF materials among the files provided
for which the ``<MATCH-EXPR>`` applies, and also all the variables
and associated values appearing in the ``<MATCH-EXPR>``.
Wildcards in file names are supported, e.g. ``*.endf``.
The exit code follows the ``grep`` convention: ``0`` if at least one
material matched, ``1`` if none did, and ``2`` if the query is invalid
or a file or material could not be parsed -- so ``match`` can be used
as a test in a script.

.. note::

   The ``match`` command needs the `Lark <https://github.com/lark-parser/lark>`_
   package to interpret ``<MATCH-EXPR>``. It is an optional dependency
   that can be installed with the ``cli`` extra:

   .. code:: bash

      python -m pip install "endf-parserpy[cli]"

The ``<MATCH-EXPR>`` is composed of order relations between
symbol names (provided as EndfPath) and numbers, e.g.
``/3/1/ZA >= 26056`` that are potentially connected by logical
operators, e.g. ``/3/1/ZA <= 25056 & /1/451/LRP == 1``.

.. note::

   Please be aware that all :ref:`EndfPaths <endf_path_class>`
   must start with a ``/`` character, e.g. ``/3/1/ZA``. A query with a
   path without the slash, as any other syntax error in the query, gives
   an error message (``invalid query ...``, with a hint about the slash)
   and the exit code ``2``.


In more detail, the order relations ``==``, ``!=``, ``>``, ``>=``, ``<``, ``<=``
are supported. Regarding the logical operators, the unary ``not`` operator is
implemented by prefixing a relation by ``!``, e.g. ``! /3/1/ZA == 0``.
In addition, the following binary logical operators are supported:
logical-and ``&`` and logical-or ``|``. Brackets to group logical
expressions are also implemented. An example, showcasing the explained capabilities is given by

.. code-block:: bash

   endf-cli match --query "! /1/451/ZA == 0 & (/3/1/AWR <= 1000 | /3/1/ZA > 0)" *.endf

An advanced feature is the asterik wildcard ``*`` in an EndfPath, useful
for finding matches within arrays of values or subsections. For instance,
to match files whose energy mesh for the total cross section contains
energies of 1 MeV or more, execute

.. code-block:: bash

   endf-cli match --query "/3/1/xstable/E/* >= 1e6" *.endf

The asterisk can appear at any position in the EndfPath.
For instance, to match MF3/MT sections with a q-value
greater than zero, run

.. code-block:: bash

   endf-cli match --query "/3/*/QM > 0" *.endf


Regarding the use of the asterisk, be aware that a command, such as

.. code-block:: bash

   endf-cli match --query "/3/*/QM > 0 & /3/*/ZA > 26056" *.endf

will also produce a match for a file if the individual comparisons
match for different sections, e.g. ``QM > 0`` for ``/3/1`` and
``ZA > 26056`` for ``/3/2``.

However, sometimes the desired behavior is to find a section where
both comparison relations are satisfied at the same time. This can
be accomplished with **EndfPath prefixes**:

.. code-block:: bash

   endf-cli match --query "/3/*( /QM > 0 & /ZA > 26056 )" *.endf

As can be seen, if a bracket is prefixed with an EndfPath, all
paths within the bracket will be relative to the outer path.
Therefore, this example invocation will only return MF3/MT sections
were both conditions are satisfied at the same time.
*As an important reminder, every EndfPath (and also the EndfPath prefix)
must start with a slash.*

EndfPath prefixes can also be nested, e.g.

.. code-block:: bash

   endf-cli match --query "/2/151( /AWR < 1000 | /isotope/*( /ZAI > 2000 ))" *.endf

Example output of this command may look like this:

.. code-block::

   match: n_2925_29-Cu-63_2.endf
     2/151/AWR = 62.389
     2/151/isotope/1/ZAI = 29063.0
   match: n_2925_29-Cu-63.endf
     2/151/AWR = 62.389
     2/151/isotope/1/ZAI = 29063.0
