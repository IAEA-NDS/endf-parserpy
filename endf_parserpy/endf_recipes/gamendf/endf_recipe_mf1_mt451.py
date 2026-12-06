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
ENDF_RECIPE_MF1_MT451 = """

# MF1/MT451 recipe for a GENDF tape (file) prepared by the NJOY2016 module
# GAMINR (photo-atomic data). The section gives the photon group structure
# of the multigroup data of the material. The number -1 in the HEAD record
# marks the tape as a GENDF tape. Source of the layout: gaminr.f90,
# subroutine gaminr, and the NJOY2016 manual, GROUPR, section 8.17 ("for
# photoatomic GENDF files produced by the GAMINR module, the photon group
# structure is stored in ngn and egn, and the number of photon groups is
# given as ngg=0").
#
# NJOY writes no SEND record after this section, but directly the FEND
# record (see the tape structure of the flavor in __init__.py).

# var MAT:     Material number
# var ZA:      ZA = (1000.0 * Z) + A = ZA number
# var AWR:     Ratio of the mass of the material to that of the neutron
# var NTW:     Number of title words (1)
# var NGN:     Number of photon groups
# var TITLE[i]: Title word i (i=1 to NTW): the bytes of the title card of
#              GAMINR read as a number, a value without meaning
# The list ends with 0.0 (no second group structure, NGG=0).
# var SIGZ:    The value in the place of the sigma zero (NZ=1): GAMINR
#              writes there its parameter emax (1e12)
# var EGN[i]:  i-th photon group boundary in eV (i=1 to NGN+1, ascending)

[MAT, 1, 451/ ZA, AWR, 0, 1, -1, NTW] HEAD
[MAT, 1, 451/ 0.0, 0.0, NGN, 0, NTW+NGN+3, 0/
    {TITLE[i]}{i=1 to NTW}
    SIGZ
    {EGN[i]}{i=1 to NGN+1}
    0.0 ] LIST
"""
