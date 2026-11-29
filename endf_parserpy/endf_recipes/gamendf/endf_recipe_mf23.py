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
ENDF_RECIPE_MF23 = """
# MF23 recipe of a GENDF tape (file) prepared by the NJOY2016 module
# GAMINR: photo-atomic group cross sections, one rule for all MT numbers
# (MT501 total, MT502 coherent, MT504 incoherent, MT516 pair production,
# MT522 photoelectric absorption, MT525 heating; ENDF-5: MT602, MT621).
# Source: gaminr.f90 (subroutines gaminr and dspla).
#
# The HEAD record is followed by one LIST record per photon group written
# (FLUX, SIGMA); GAMINR does not write the groups below the threshold or
# whose values are all zero, but always the last group (IG = NGI), which
# ends the section. The first field of the records is 0 (no temperature).
#
# Indices (continuous, starting at 1): i, record of the section, photon
# group IG[i] with the bounds EGN[IG[i]], EGN[IG[i]+1] of MF1/MT451.
# For MT525 (MT621), SIGMA is the total heating (eV-b) accumulated by
# GAMINR from the heating of MT502, MT504 and MT516.

# var MAT:     Material number
# var MT:      Reaction number
# var ZA:      ZA = (1000.0 * Z) + A = ZA number
# var AWR:     Ratio of the mass of the material to that of the neutron
# var NGI:     Number of photon groups
# var IG[i]:   Photon group of record i
# var IG2LO[i]: Index written by GAMINR (no meaning for cross sections)
# var FLUX[i]: Group flux (weighting function)
# var SIGMA[i]: Group cross section (barn), or heating for MT525/621

[MAT, 23, MT/ ZA, AWR, 1, 1, 0, NGI] HEAD
repeat [i=1]:
    [MAT, 23, MT/ 0.0, 0.0, 2, IG2LO[i], 2, IG[i]/
        FLUX[i] SIGMA[i] ] LIST
until IG[i] == NGI
SEND
"""
