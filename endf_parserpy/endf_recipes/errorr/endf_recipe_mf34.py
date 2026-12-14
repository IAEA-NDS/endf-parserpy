###################################################################
#
# Author(s):       Daniel L. Aldama, Georg Schnabel
# Email:           dlopezaldama@gmail.com, g.schnabel@iaea.org
# Creation date:   2026/12/07
# Last modified:   2026/12/14
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
###################################################################

# Compatibility (D. L. Aldama, 2026/12/14): this recipe reads the ERRORR
# MF34 tapes of NJOY2016.80 (LANL; MT251, legord = 1) and those of
# NJOY2016-IAEA/NDS with its extensions (MT254 for the first inelastic
# level, MT291-299 with legord > 1 or il0 > 0), as checked with the
# tapes of the NJOY2016.80 test problems and with new runs of the code.

ENDF_RECIPE_MF34 = """
# MF34 recipe for an ERRORR angular distribution covariance tape (file)
# prepared using NJOY2016 (ITAPE=-11, mfcov=34).
# MF34/MT is used to specify the group averaged covariance matrices of the
# laboratory Legendre moments:
#   MT251 (MT254): covariance of mu-bar (a_1), elastic scattering (first
#                  inelastic level, MT51; NJOY2016-IAEA/NDS only); one
#                  subsection (1,1)
#   MT291 (MT292): covariances of the moments a_l of MF3/MT291 (MT292),
#                  blocks (L,L1), L <= L1 <= NL (NJOY2016-IAEA/NDS,
#                  legord > 1 or il0 > 0); blocks (0,L1) with il0 = 1 or 2:
#                  covariance of the relative magnitude a_0 = dsigma/sigma
#                  with a_L1; block (0,0) with il0 = 2: relative covariance
#                  of the cross section
#   MT295 (MT296): covariances of the components sigma*a_l of MF3/MT295
#                  (MT296), blocks (L,L1), 0 <= L <= L1 <= NL
#                  (NJOY2016-IAEA/NDS, il0 = 2)

# var MAT:     Material number
# var MT:      Reaction number (251, 254, 291-299)
# var ZA:      ZA = (1000.0 * Z) + A = ZA number
#              Z ... charge number of material
#              A ... mass number of material
# var AWR:     Ratio of the mass of the material to that of the neutron
# var IRELCO:  Relative (IRELCO=1) or absolute (IRELCO=0) covariances
# var NL:      Highest Legendre order (legord of the ERRORR input)
# var NBLK:    Number of subsections (blocks (L,L1))
# var subsection/*/MT1:       MT of the subsection (equal to MT)
# var subsection/*/L:         Legendre order of the rows
# var subsection/*/L1:        Legendre order of the columns
# var subsection/*/NG:        Number of energy groups
# var subsection/*/NG1[i]:    Number of consecutive groups given in row i
# var subsection/*/IG1[i]:    First group (column) given in row i
# var subsection/*/IG[i]:     Group (row) of row i
# var subsection/*/COV[i,j]:  Covariance between the moment of order L in
#                             group IG[i] and the moment of order L1 in
#                             group IG1[i]+j-1

# Here a subsection is a block of Legendre orders (L,L1) of the same
# reaction (MT1 = MT), not a pair of reactions (MT,MT1) as in MF33, MF35
# and MF40. The rows are given as in MF33: the last row of a subsection
# is always given explicitly and terminates it.

[MAT, 34, MT/ ZA, AWR, 0, IRELCO, NL, NBLK] HEAD
for k=1 to NBLK:
    (subsection[k])
        [MAT, 34, MT/ 0.0, 0.0, MT1, L, L1, NG] CONT
        repeat [i=1]:
          [MAT, 34, MT/ 0.0, 0.0, NG1[i], IG1[i], NG1[i], IG[i] /
              {COV[i,j]}{j=1 to NG1[i]}] LIST
        until IG[i] == NG
    (/subsection[k])
endfor
SEND
"""
