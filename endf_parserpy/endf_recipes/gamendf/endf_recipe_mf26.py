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
ENDF_RECIPE_MF26 = """
# MF26 recipe of a GENDF tape (file) prepared by the NJOY2016 module
# GAMINR: photo-atomic group-to-group transfer matrices, one rule for all
# MT numbers (MT502 coherent, MT504 incoherent, MT516 pair production).
# Source: gaminr.f90 (subroutines gaminr and dspla).
#
# One LIST record per photon group written: FLUX(NL), MATRIX(NL,NG2-1).
# GAMINR removes the heating column(s) of its internal array before
# writing (one, and two for MT504); MT516 is written with NL = 1 (the
# annihilation photons). The first field of the records is 0. The last
# group (IG = NGI) is always written and ends the section.
#
# Indices (continuous, starting at 1):
#   i   record of the section, photon group IG[i]
#   j   secondary group IG2LO[i]+j-1, j = 1 to NG2[i]-1
#   il  Legendre order il-1, il = 1 to NL
# Group bounds: EGN of MF1/MT451. The values after the flux are divided by
# the flux (group-to-group cross sections, barn).

# var MAT:     Material number
# var MT:      Reaction number
# var ZA:      ZA = (1000.0 * Z) + A = ZA number
# var AWR:     Ratio of the mass of the material to that of the neutron
# var NL:      Number of Legendre orders
# var NGI:     Number of photon groups
# var IG[i]:   Photon group of record i
# var NG2[i]:  Number of positions of record i (1 + number of secondary
#              groups)
# var IG2LO[i]: First secondary group of record i
# var FLUX[i,il]: Group flux
# var MATRIX[i,j,il]: Cross section from group IG[i] to the secondary
#              group IG2LO[i]+j-1, Legendre order il-1

[MAT, 26, MT/ ZA, AWR, NL, 1, 0, NGI] HEAD
repeat [i=1]:
    [MAT, 26, MT/ 0.0, 0.0, NG2[i], IG2LO[i], NL*NG2[i], IG[i]/
        {FLUX[i,il]}{il=1 to NL}
        {{MATRIX[i,j,il]}{il=1 to NL}}{j=1 to NG2[i]-1} ] LIST
until IG[i] == NGI
SEND
"""
