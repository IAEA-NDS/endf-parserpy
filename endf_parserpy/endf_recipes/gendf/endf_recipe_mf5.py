###################################################################
#
# Author(s):       Daniel L. Aldama, Georg Schnabel
# Email:           dlopezaldama@gmail.com
# Creation date:   2026/11/29
# Last modified:   2026/11/29
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
###################################################################

ENDF_RECIPE_MF5_MT18 = """
# MF5/MT18 recipe of a GENDF tape (file) prepared by the NJOY2016 module
# GROUPR: fission spectrum chi computed by the short-cut method (input
# mfd=5, mtd=18). NJOY2016 manual, GROUPR, sections 8.17 and the list of
# mfd values ("fission chi by short-cut method"); groupr.f90 (subroutines
# groupr and displa, "normalized fission spectrum").
#
# One LIST record with IG = NGI, without a flux; NL = NZ = 1.
#
# Index: j = 1 to NG2, the secondary (outgoing) group IG2LO+j-1; its
# energy bounds are EGN[IG2LO+j-1] and EGN[IG2LO+j] of MF1/MT451.

# var MAT:    Material number
# var ZA:     ZA = (1000.0 * Z) + A = ZA number
# var IZAM:   0.0 (see the recipe of MF3)
# var LRFLAG: 0
# var NGI:    Number of neutron groups
# var TEMPIN: Temperature in Kelvin
# var NG2:    Number of secondary groups of the spectrum
# var IG2LO:  First secondary group of the spectrum
# var CHI[j]: Normalized fission spectrum in group IG2LO+j-1

[MAT, 5, 18/ ZA, IZAM, 1, 1, LRFLAG, NGI] HEAD
[MAT, 5, 18/ TEMPIN, 0.0, NG2, IG2LO, NG2, NGI/
    {CHI[j]}{j=1 to NG2} ] LIST
SEND
"""

ENDF_RECIPE_MF5_MT455 = """
# MF5/MT455 recipe of a GENDF tape (file) prepared by the NJOY2016 module
# GROUPR: delayed neutron spectra (input mfd=5, mtd=455). NJOY2016 manual,
# GROUPR, section 8.17: "for delayed neutron spectra (MF=5), NL is used to
# index the time groups, NZ is 1, and there is only one incident energy
# record (IG=IGN). The array A contains LAMBDA(NL), CHID(NL,NG2-1)".
#
# Indices: k = 1 to NL, the family (time group) of delayed neutrons;
# j = 1 to NG2-1, the secondary group j (CHID starts at the first group:
# GROUPR writes the spectra of all secondary groups, IG2LO = 1).

# var MAT:       Material number
# var ZA:        ZA = (1000.0 * Z) + A = ZA number
# var IZAM:      0.0 (see the recipe of MF3)
# var NL:        Number of families of delayed neutrons
# var LRFLAG:    0
# var NGI:       Number of neutron groups
# var TEMPIN:    Temperature in Kelvin
# var NG2:       1 + number of secondary groups of the spectra
# var IG2LO:     First secondary group (1)
# var LAMBDA[k]: Decay constant of family k (1/s)
# var CHID[k,j]: Normalized spectrum of family k in secondary group j

[MAT, 5, 455/ ZA, IZAM, NL, 1, LRFLAG, NGI] HEAD
[MAT, 5, 455/ TEMPIN, 0.0, NG2, IG2LO, NL*NG2, NGI/
    {LAMBDA[k]}{k=1 to NL}
    {{CHID[k,j]}{k=1 to NL}}{j=1 to NG2-1} ] LIST
SEND
"""
