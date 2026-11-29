.. _gendf_files_sec:

GENDF Files
===========

GENDF (groupwise ENDF) is the output format of the multigroup
modules GROUPR and GAMINR of NJOY2016:

- GROUPR gives neutron and photon production data;
- GAMINR gives photo-atomic data.

A GENDF tape keeps the line layout of ENDF-6: 11-character fields,
the MAT/MF/MT columns, and HEAD and LIST records. Its content is
multigroup data instead of pointwise data:

- the group structures;
- the group fluxes;
- group cross sections and ratio quantities, such as nubar;
- spectra;
- transfer matrices.

The ENDF-6 formats manual does not describe GENDF. The NJOY2016 manual
describes it for GROUPR (sections 8.6 and 8.17), and the flavors follow
the records as GROUPR and GAMINR write them (subroutines ``groupr``,
``displa`` and ``getff`` of ``groupr.f90``, ``gaminr`` and ``dspla`` of
``gaminr.f90``). The tapes of the two modules are read with two flavors:

- ``gendf`` for the tapes of GROUPR;
- ``gamendf`` for the tapes of GAMINR.

The MF numbers 23 and 26 have different meanings on the two kinds of
tapes (GROUPR: triton and residual nucleus production matrices; GAMINR:
photo-atomic cross sections and matrices).

.. note::

   The flavors are **experimental**. They have no
   :ref:`layout version <layout_versions_sec>` yet, and their layout may
   still change in a later release. In particular, the representation
   of a whole material as the list of its sections (see below) is
   experimental until it has been checked on a larger set of tapes.

Reading a GENDF tape
--------------------

GENDF tapes are arranged differently from ENDF-6 tapes:

- **Framing.** NJOY writes no SEND record after MF1/MT451, a FEND
  record after MF1 only (none between the other MFs of a material),
  and the columns 1-66 of the SEND, FEND, MEND and TEND records blank.
- **Section order.** The sections are written in the order in which
  they were requested, which need not be ascending in MF and MT; GAMINR
  alternates MF23 and MF26.
- **Repeated sections.** GROUPR writes nuclide production (input
  ``mfd`` = 1zzzaaam to 4zzzaaam) as additional MF3 sections with the
  MT of the reaction, e.g. three MF3/MT102 sections that differ in
  ``IZAM``.

These rules are the *tape structure* of the flavors (see
:class:`~endf_parserpy.TapeStructure` and
:func:`~endf_parserpy.endf_recipes.get_tape_structure`), which both
parsers, :class:`~endf_parserpy.EndfFile`, ``parse_tape_file`` and
``endf-cli validate --endf_format gendf`` (or ``gamendf``) use. A
material is the **list of its sections** in the order of the tape: the
first element is the tape head, the others are the sections, each a
dictionary with the keys ``MAT``, ``MF`` and ``MT``, or a list of lines
for a section that is not parsed (``exclude``/``include``).

.. code:: python

   from endf_parserpy import EndfParserCpp

   parser = EndfParserCpp(endf_format="gendf")
   material = parser.parsefile("gendf.tape")      # one material
   tpid, *sections = material                     # the tape head first
   for section in sections:
       print(section["MF"], section["MT"])
   mf1 = sections[0]                              # MF1/MT451
   print(mf1["TEMPIN"], mf1["NGN"], mf1["SIGZ"])
   lines = parser.write(material)                 # the tape again

Written back, a material gives the end records of the tape structure.
With ``preserve_value_strings=True``, the float numbers are written as
they were read; the integers, the end records and the sequence numbers
in columns 76-80 are written in the standard form. Since NJOY writes
them in this form, GROUPR and GAMINR tapes are written back byte for
byte (all sample tapes and test files, and the GENDF tapes of
FENDL-3.2); a tape that deviates from this form is not.

``material_form="dict"`` asks for the nested form ``{MF: {MT:
section}}`` instead, which raises an error for a material with repeated
sections; a material without them is written back from the nested form
with its sections in ascending order.

GROUPR writes the data of every temperature as a separate material with
the same MAT number. ``parsefile`` reads one material and raises an
error for a tape of several (from :class:`~endf_parserpy.EndfParserPy`
``No MF/MT section allowed after the MEND record: parse reads one
material; use parse_tape ...``, from :class:`~endf_parserpy.EndfParserCpp`
``No MF/MT section allowed after MEND/TEND record``); read a tape of
several with ``parse_tape_file`` (a list of materials) or with
:class:`~endf_parserpy.EndfFile`:

.. code:: python

   from endf_parserpy import EndfFile, EndfParserPy

   parser = EndfParserPy(endf_format="gendf")
   with EndfFile("gendf.tape", parser=parser) as tape:
       material = tape[0]            # the first material (temperature)
       mf1 = material[1, 451]
       sec = material[3, 1]          # total cross section
       print(material.sections())    # in the order of the tape

``tape.by_mat(mat, occurrence=k)`` selects the ``k``-th temperature of
a material (see :doc:`multi-material files <multimaterial_files>`). A
section that occurs several times in a material is selected by its
occurrence: ``material[3, 102, k]`` or ``material["3/102#k"]`` is the
``k``-th MF3/MT102 section (counting from 0), and ``material[3, 102]``
raises an ``AmbiguousSectionError`` (see :ref:`sections of a material
<endf_path_sections>`). The same keys replace and delete it, and
``material.insert_section(section)`` adds a further one. ``to_string``
and ``export`` write all of them, in their order.

The tool ``tools/check_gendf_roundtrip.py`` of the source repository
checks the round trip of every section of a tape, and of the whole tape
through ``parse_tape``/``write_tape`` and ``EndfFile``.

MF numbers on the tape
----------------------

The MF number of a section of a GROUPR tape is not always the ``mfd``
of the input card. GROUPR writes ``mfd`` = 8 (neutron matrix from MF6
of the evaluation) as MF6, ``mfd`` = 17 and 18 (photon matrices from
MF13 cross sections and from MF6) as MF16, ``mfd`` = 31-36 (charged
particle matrices from MF4) as MF21-MF26, and the nuclide production
(``mfd`` = 1zzzaaam-4zzzaaam, 40000000) as MF3. In the explicit input
mode it changes ``mfd`` = 13 to 12, 16 to 17 or 18, and 21-26 to 31-36
where the evaluation requires it. A GROUPR tape therefore has only
MF1, 3, 5, 6, 12, 13, 16 and 21-26; the recipes describe the tape, not
the input card.

Dictionary layout
-----------------

The data have the names of the NJOY2016 manual (FLUX, SIGMA, RATIO,
MATRIX, LAMBDA, CHID, ...). All arrays have **continuous indices from 1**:
the records of a section are counted in the order of the tape, and the
group of each record is given by the variables ``IG``, ``IG2LO`` and
``NG2`` of the record. NJOY omits the groups below the threshold of a
reaction, above the highest energy of the evaluation and those whose
values are all zero, but always writes the last group, so that the
record of group ``g`` is found by its ``IG`` value, not by its
position. The parser does not build matrices; the comments at the start
of each recipe (``get_recipe_dict("gendf")``) explain all indices.

Common to all records:

- the index ``iz`` is the sigma zero ``SIGZ[iz]`` of MF1/MT451 and
  ``il`` the Legendre order ``il-1``;
- GROUPR numbers the groups in the order of increasing energy; the
  group bounds are ``EGN`` (incident and secondary neutrons, charged
  particles) and ``EGG`` (secondary photons) of MF1/MT451;
- the values after the flux are divided by the flux of the same
  Legendre order and sigma zero, i.e. they are group-averaged cross
  sections, ratios or group-to-group cross sections; the Legendre
  components are those of the angular distribution without the factor
  (2l+1)/2 (P1/P0 is the mean cosine).

**MF1/MT451** (both flavors):

.. list-table::
   :header-rows: 1

   * - Key
     - Content
   * - ``ZA``, ``AWR``
     - ZA number and mass ratio of the material
   * - ``NZ``, ``NTW``
     - number of sigma zero values and of title words (``gendf``)
   * - ``TEMPIN``
     - temperature in Kelvin (``gendf``)
   * - ``NGN``, ``NGG``
     - number of neutron and photon groups (``gamendf``: ``NGN`` is the
       number of photon groups, no ``NGG``)
   * - ``TITLE[k]``
     - title word: 0.0 for GROUPR, the bytes of the title card read as a
       number for GAMINR
   * - ``SIGZ[k]``
     - sigma zero values in barn (``gamendf``: one value ``SIGZ``, the
       parameter emax = 1e12 of GAMINR)
   * - ``EGN[k]``, ``EGG[k]``
     - group bounds in eV, ascending

The HEAD record of this section has ``-1`` in its N1 field, the marker
of a GENDF tape.

**HEAD record of the other sections:** ``ZA``, ``IZAM`` (``gamendf``:
``AWR``), ``NL``, ``NZ``, ``LRFLAG``, ``NGI``. ``IZAM`` is 0.0 except
for nuclide production: ZA*10+isomer (zzzaaam), ZZZAAA.SSS with the
level number (input card 9a), or -1 for fission products. A value
with a fractional part (ZZZAAA.SSS) is written in F form with 3
decimals, F11.3 (``"  95242.002"``), so that the level is not lost and
the field always begins with a blank, also for Z >= 100; other values
of ``IZAM`` and all other fields are written as usual. GROUPR writes 4
decimals (``" 95242.0020"``, the last always 0): to write a tape of
NJOY back byte for byte, read it with ``preserve_value_strings=True``,
which keeps the original strings.

**Cross sections, MF3** (``gendf``): ``IG[i]``, ``NG2[i]``,
``IG2LO[i]``, ``FLUX[i,iz,il]``, ``SIGMA[i,iz,il]``, and for the ratio
quantities (``NG2[i]`` = 3, e.g. MT251-253, MT452, MT455, MT456)
``RATIO[i,iz,il]`` with ``SIGMA`` the cross section of the reaction.
The recipe tells the two kinds of sections apart by reading ahead the
value of ``NG2``, not by MT numbers. For MT301, MT443 and MT444,
``SIGMA`` is the KERMA factor or the damage energy production cross
section (eV-b).

**Transfer matrices, MF6, MF16, MF21-MF26** (``gendf``), and **photon
production cross sections, MF12, MF13** (``gendf``). GROUPR writes the
fission neutrons (MF6/MT18) and the photons of fission and capture
(MF16 and MF12/MF13, MT18, MT102) at low incident energies with a
spectrum that does not depend on the incident energy (NJOY2016 manual,
section 8.6). Such a section has up to three kinds of records, each
with its own continuous index:

.. list-table::
   :header-rows: 1

   * - Records
     - Keys
   * - spectrum record (``IG`` = 0), at most one
     - ``IGSPEC`` (0), ``NG2SPEC``, ``IG2LOSPEC``, ``SPEC[j,iz,il]``:
       spectrum in the secondary group ``IG2LOSPEC+j-1``
   * - production records (``IG2LO`` = 0, ``NG2`` = 2), index ``k``
     - ``IGPROD[k]``, ``IG2LOPROD[k]`` (0), ``FLUXPROD[k,iz,il]``,
       ``PROD[k,iz,il]``: production cross section of group
       ``IGPROD[k]``; the matrix row is ``PROD`` times ``SPEC``
   * - matrix records, index ``i``
     - ``IG[i]``, ``NG2[i]``, ``IG2LO[i]``, ``FLUX[i,iz,il]``,
       ``MATRIX[i,j,iz,il]``: cross section from group ``IG[i]`` to
       the secondary group ``IG2LO[i]+j-1``, j = 1 to ``NG2[i]-1``
       (MF12, MF13: ``SIGMA[i,iz,il]``)

The number of production records is not written on the tape; the loop
over them ends by reading the next record ahead (``until ...
[lookahead=1]``, see :doc:`format extensions <format_extensions>`).

**Spectra, MF5** (``gendf``, one record): MT18 ``NG2``, ``IG2LO`` and
``CHI[j]`` (the fission spectrum in group ``IG2LO+j-1``); MT455
``LAMBDA[k]`` (decay constant of family k, ``NL`` families) and
``CHID[k,j]`` (spectrum of family k in group j).

**GAMINR, MF23 and MF26** (``gamendf``): one rule for all MT numbers.
MF23 ``IG[i]``, ``IG2LO[i]``, ``FLUX[i]``, ``SIGMA[i]`` (MT525 or 621:
the heating); MF26 ``IG[i]``, ``NG2[i]``, ``IG2LO[i]``, ``FLUX[i,il]``,
``MATRIX[i,j,il]``.

With ``array_type="numpy"``, the values of each record are a numpy
array, e.g. ``MATRIX[i]`` of shape ``(NG2[i]-1, NZ, NL)`` and
``FLUX[i]`` of shape ``(NZ, NL)``.

Example: the group cross sections and a dense transfer matrix from the
P0 component at infinite dilution:

.. code:: python

   import numpy as np
   from endf_parserpy import EndfFile, EndfParserPy

   parser = EndfParserPy(endf_format="gendf", array_type="numpy")
   with EndfFile("gendf.tape", parser=parser) as tape:
       material = tape[0]
       ngn = material[1, 451]["NGN"]
       sec = material[3, 1]
       for ig, flux, sigma in zip(sec["IG"], sec["FLUX"], sec["SIGMA"]):
           print(ig, flux[0, 0], sigma[0, 0])
       sec = material[6, 18]
       matrix = np.zeros((ngn, ngn))
       for ig, ig2lo, row in zip(sec.get("IG", []), sec.get("IG2LO", []),
                                 sec.get("MATRIX", [])):
           p0 = row[:, 0, 0]
           matrix[ig - 1, ig2lo - 1 : ig2lo - 1 + len(p0)] = p0
       if "PROD" in sec:
           lo = sec["IG2LOSPEC"] - 1
           spec = sec["SPEC"][:, 0, 0]
           for ig, prod in zip(sec["IGPROD"], sec["PROD"]):
               matrix[ig - 1, lo : lo + len(spec)] = prod[0, 0] * spec

Limitations
-----------

- To write the numbers in the forms of NJOY, parse with
  ``preserve_value_strings=True``. Writing from the values with
  ``prefer_noexp=True`` and ``standard_form_on_tie=True`` gives the
  forms of NJOY in most fields, but drops the trailing zeros that NJOY
  keeps in its nine-digit form (``1.4400001`` instead of
  ``1.44000010``).
