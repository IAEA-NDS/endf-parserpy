# Design Note — Semantic recipes for the GENDF flavors

Status: **implemented on the branch, for review by G. Schnabel** (D. L. Aldama)
Branch: `gendf_semantic` (from 0.19.0)
Replaces: the generic `ANS[i,it,iz,il]` recipes of the experimental `gendf` flavor (0.19.0)

## 1. Goal

The recipes themselves give the physical meaning of each value, as the NJOY2016
manual (GROUPR, section 8.17 "GENDF Output") describes it, so that a user reads
FLUX, SIGMA, RATIO, MATRIX, ... directly instead of decoding positions of `ANS`.
One recipe file per MF, with the header, comments and `# var` lines in the style
of the `errorr` recipes (MF1/MT451, MF3, MF33).

## 2. Decisions taken (29 Nov 2026)

1. **Two flavors.** `gendf` for GROUPR tapes and `gamendf` for GAMINR tapes
   (normally different tapes). MF23/MF26 mean different things in each
   (GROUPR: triton and residual production matrices; GAMINR: photo-atomic
   cross sections and matrices).
2. **The recipes are replaced** (the 0.19.0 `gendf` flavor is experimental).
3. **Names as in the NJOY manual:** FLUX, SIGMA, RATIO, MATRIX, LAMBDA, CHID;
   SPECTRUM and PRODUCTION for the special records of section 8.6 (IG=0
   spectrum record, IG2LO=0 production records), as the user expects from the
   NJOY manual (DLA, 29 Nov 2026).
4. **The variant is chosen inside one recipe per MF by reading ahead**
   (`if ... [lookahead=1]`), as in the ENDF-6 recipes of MF32/MF33, never by a
   list of MT numbers ("today these are the ratios, tomorrow others"):
   - MF3: `NG2[i] == 3` -> FLUX, RATIO, SIGMA; else FLUX, SIGMA.
     Checked: displa forces ilo=2 and keeps ihi>=3 for ratio quantities
     (sigma=0 is replaced by `big`), so every ratio record has NG2=3, also the
     last-group record; vectors always NG2=2.  FENDL-3.2d (192 .g tapes):
     MT251/252/253 121 344 records all NG2=3; all other MF3 records (952 304,
     incl. MT259) NG2=2.  MT452 (U-238 test tape) NG2=3.
   - Matrices (MF6, MF16, MF21-MF26 of GROUPR): `IG == 0` (first record)
     -> SPECTRUM, read before the loop; in the loop `IG2LO[i] == 0`
     [lookahead=1] -> FLUX, PRODUCTION; else FLUX, MATRIX (see section 3).
5. **IZAM** in the HEAD of every `gendf` section (real, C2 field), 0.0 when not
   used. GROUPR writes `scr(2)=izam`: ZA*10+isomer for nuclide production
   (mfd = 1zzzaaam..4zzzaaam, written as MF3), ZZZAAA.SSS (`fzam`) with card9a,
   -1 for fission products (mfd=40000000), 0 otherwise.  GROUPR writes a
   fractional IZAM in F form with 4 decimals (`" 95242.0020"`, the last
   always 0, the field filled for Z >= 100).  Both writers use F11.3 for
   the IZAM field only (`"  95242.002"`; `izam_fixed_form` in
   `interpreter/fortran_utils.py`, `cpp_write_izam_field` in the C++ writer,
   used by the code generator for a field holding only the variable IZAM),
   so that the level survives writing from values and the field always
   begins with a blank, safer for other codes reading the tape.  A byte for
   byte copy of an NJOY tape: read with `preserve_value_strings=True`
   (DLA, 29 Nov 2026).  Checked on the
   FENDL-3.2d .g tapes: 26 378 MF3/MF6/MF16 sections, all 0.0.  The manual
   says "AWR" there, the code does not write it.  `gamendf`: AWR (GAMINR
   writes the AWR, e.g. Fe-56 5.536730+1 on the FENDL .gam tapes).
6. **No special names for heating or damage:** MF3 MT301/443/444 (GROUPR) and
   MF23 MT525/621 (GAMINR) keep SIGMA; the `# var` says that it is the KERMA,
   damage energy or heating in eV-b.  One rule per MF.
7. **gamendf:** MF1/MT451; MF23 one vector rule (FLUX, SIGMA) for all MT;
   MF26 one matrix rule (FLUX, MATRIX); first field of the LIST records 0
   (no temperature); GAMINR removes the heating column(s) of MF26 before
   writing (two for MT504); MT516 P0 only.

## 3. Indexing: continuous indices (29 Nov 2026, DLA)

The arrays are indexed by **continuous** indices, record i = 1, 2, ... and
position j = 1..NG2[i]-1 (or 1..NG2[i]), as COV[i,j] of the `errorr` MF33
recipe, and the user moves in the matrix with the stored IG[i], NG2[i],
IG2LO[i] (and NGI, NGN/NGG of MF1/MT451), not by group numbers used as keys.

Reason (checked with a prototype): indexing by the group number read from the
record (FLUX[IG[i],..], MATRIX[IG[i],ig2,..]) parses and writes back, but the
indices are not continuous (groups below threshold or all-zero are not
written; the secondary groups start at IG2LO).  With `array_type="numpy"` the
arrays then become Python lists padded with None (U-238 MF6/MT2: FLUX a list of
30 with 27 None), not numpy arrays.  Continuous indices give proper arrays and
follow the convention of the other recipes.

Intended form (29 Nov 2026, DLA): the data stay as GENDF gives them, in
continuous arrays; the parser does not build matrices (endf-userpy does).

- vector:   FLUX[i,iz,il], SIGMA[i,iz,il]                 (group IG[i])
- ratio:    FLUX[i,iz,il], RATIO[i,iz,il], SIGMA[i,iz,il]
- matrix:   FLUX[i,iz,il], MATRIX[i,j,iz,il], j=1..NG2[i]-1 (normal rows;
            secondary group IG2LO[i]+j-1).
- production: FLUX[i,iz,il], PRODUCTION[i,iz,il] for the records with
            IG2LO[i]=0 (NG2[i]=2): production cross section of group IG[i];
            its matrix row is PRODUCTION times SPECTRUM (built in endf-userpy).
- spectrum: the IG=0 record, read once before the loop of the records
            (lookahead IG==0), its parameters as scalars (names to be chosen,
            e.g. NG2SP, IG2LOSP) and SPECTRUM[j,iz,il], j=1..NG2SP (group
            IG2LOSP+j-1).  It is not counted in i, so FLUX[i] has no gap.
- MF5: MT18 CHI[j]; MT455 LAMBDA[k], CHID[k,j]

Production and matrix records share the record counter i (DLA decision, to
follow the NJOY manual): the number of production records cannot be known
before reading them (GROUPR writes the spectrum record IG=0 before the group
loop, then the production records of groups 1..jconst, IG2LO=0, NG2=2, then the
normal rows; jconst is computed in getff from econst, the energy where the
E-dependence of the spectrum begins, and is not written on the tape), and the
grammar has no lookahead in `until` for a second loop.  So PRODUCTION[i] is
continuous for i=1..NP (the production records come first) and MATRIX[i,..]
starts at i=NP+1; FLUX[i], IG[i], IG2LO[i], NG2[i] are continuous for all
records.  With array_type="numpy", MATRIX is a list (it is ragged anyway, NG2
varies per row) whose first NP entries are None.

The header comments of each recipe explain all indices (i, j, iz, il), the
group of record i (IG[i]), the secondary group (IG2LO[i]+j-1), the production
records and the energies (EGN/EGG of MF1/MT451).

## 4. Input mfd and MF written on the tape (groupr.f90)

The MF of a GENDF section is not always the mfd requested in the input:
- mfh = mfd, except: mfd=8 (neutron matrix from MF6) -> MF6; mfd=17 (photon
  matrix from MF13 cross sections) and mfd=18 (from MF6) -> MF16;
  mfd=31-36 (charged-particle matrices from MF4) -> MF21-MF26;
  mfd>=10000000 (nuclide production 1zzzaaam-4zzzaaam, 40000000) -> MF3
  (several MF3 sections with the same MT, told apart by IZAM).
- Before that, in the explicit input mode (iauto=0): mfd=13 becomes 12 when
  MF12 of the evaluation has the MT (mfchk); mfd=16 becomes 17 when MF13 has
  it (and 18 for MF6 photons); mfd=21-26 become 31-36 when the distribution
  is in MF4 (mfchk2).
So a GROUPR tape has only MF1, 3, 5, 6, 12, 13, 16 and 21-26, never MF8,
17, 18 or 31-36, whatever the input; the recipes are registered for these
MF.  The recipes describe the tape, not the input card.

MF12 and MF13 can also have the constant-spectrum records (IG=0 and
IG2LO=0, e.g. O-16 MF12/MT102 of the test files, IG=0 record with NG2=1):
GROUPR sets econst for MT18, MT19, MT102, MT452, MT455, MT456 for every
mfd except 3, 8 and 18 (subroutine init); hence MF12/MF13 have their own
recipe (spectrum + production + cross section records) and MF3 none.

## 5. Implementation status on the branch

- Recipes gendf (vector MF3; photon vector MF12/MF13; MF5 MT18/MT455;
  matrix MF6/MF16/MF21-26) and gamendf (MF1/MT451, MF23, MF26).
- `until <cond> [lookahead=n]`: grammar text, recipe parser, Python
  interpreter (cycle_repeat_loop, _until_with_lookahead) and C++ code
  generator (generate_code_for_repeat_loop, _until_lookahead_code).  A
  repeat loop within the lookahead of an `if` ends when the lookahead is
  exhausted (both parsers; the C++ code read further records as headers
  before).  The C++ writer evaluates an `if` lookahead with a default
  -99999 for an absent array element, so the conditions before the matrix
  loops are written `IG2LO[1] > 0` (not `!= 0`).
- Tests: tests/test_gendf_flavor.py rewritten (both flavors, both
  parsers), tests/test_until_lookahead.py new, flavor lists and generator
  golden counts updated, the GAMINR test tape read with gamendf in
  test_cli_section_edits, test_section_edits, test_endfpath_sections.
  Whole suite with the C++ module: all pass (the `lark` package is needed
  for the query tests, as before).
- Guide gendf_files.rst rewritten (both flavors, variables, indices,
  example building a matrix with PROD x SPEC); format_extensions.rst:
  section "Loops that end by reading ahead"; CHANGELOG (Unreleased);
  tools/check_gendf_roundtrip.py: --endf_format auto|gendf|gamendf.
- Checked: the 8 test tapes, JEFF-3.3 B GENDF and FENDL-3.2d (192 .g and
  192 .gam) read and written back byte for byte with EndfParserPy and
  EndfParserCpp; equal dictionaries of the two parsers (dict, list, numpy)
  on the test tapes and on the 35 FENDL-3.2d tapes with constant-spectrum
  records.

## 6. Open questions

1. **Separate counters for PRODUCTION and MATRIX** (DLA wants both continuous
   from 1, as COV[i,j] of ERRORR, the user building the matrix from IG, IG2LO,
   NG2, as in Fortran with two counters np, nm).  The recipe language has no
   counter statement (`:=` is an abbreviation, substituted at each use), the
   `repeat` has one counter for all records, and a `for` loop needs the number
   of production records before the loop, which is not on the tape (jconst is
   internal to GROUPR; the spectrum record gives only the secondary-group
   range of the spectrum).  Needs a small grammar extension, to be discussed
   with G. Schnabel:
   (a) `until <cond> [lookahead=1]`: a production loop that stops when the
       next record is not a production record (or after IG==NGI), then the
       loop of the normal rows; each loop its own counter from 1;
   (b) a counter variable incremented per record type (MATRIX[i-NP,j]).
   Chosen (a), implemented in both parsers on this branch (same mechanism
   as the lookahead of `if`; a missing variable of the condition, e.g.
   X[k+1] after the last record, ends the loop; on writing the condition is
   evaluated with the dictionary).  To review: the semantics.
2. Names (29 Nov 2026, DLA, confirmed):
   - IG=0 record: NG2SPEC, IG2LOSPEC, SPEC[j,iz,il] (group IG2LOSPEC+j-1);
   - production records, counter k: IGPROD[k], FLUXPROD[k,iz,il],
     PROD[k,iz,il]; NG2=2 and IG2LO=0 fixed in the recipe (checked on read);
   - normal rows, counter i: IG[i], NG2[i], IG2LO[i], FLUX[i,iz,il],
     MATRIX[i,j,iz,il];
   - MF3: IG[i], IG2LO[i], FLUX, SIGMA (+ RATIO); NG2 fixed (2 or 3);
   - MF5: MT18 NG2, IG2LO, CHI[j] (manual: "fission chi by short-cut
     method", mfd=5); MT455 LAMBDA[k], CHID[k,j].
   SPEC/PROD follow GROUPR (array prod, listing labels "spec" and "prod",
   displa comments "constant spectra"/"constant productions"); the manual
   (8.6, 8.17) only says "spectrum" and "production cross section".
