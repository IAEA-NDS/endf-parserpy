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

ENDF_RECIPE_MF35 = """
# MF35 recipe for an ERRORR fission spectrum covariance tape (file)
# prepared using NJOY2016 (ITAPE=-12, mfcov=35).
# MF35/MT is used to specify the group averaged covariance matrix of the
# fission spectrum of MF5/MT, for the incident energy EFMEAN of MF5.

# var MAT:  Material number
# var MT:   Reaction number (18)
# var ZA:   ZA = (1000.0 * Z) + A = ZA number
# var AWR:  Ratio of the mass of the material to that of the neutron
# var NK:   Number of subsections
# var subsection/*/MAT1:      MAT number of the second spectrum (0: MAT)
# var subsection/*/MT1:       MT number of the second spectrum
# var subsection/*/NG:        Number of energy groups
# var subsection/*/NG1[i]:    Number of consecutive groups given in row i
# var subsection/*/IG1[i]:    First group (column) given in row i
# var subsection/*/IG[i]:     Group (row) of row i
# var subsection/*/COV[i,j]:  Covariance between the spectrum in group
#                             IG[i] and the spectrum in group IG1[i]+j-1

[MAT, 35, MT/ ZA, AWR, 0, 0, 0, NK] HEAD
for k=1 to NK:
    (subsection[k])
        [MAT, 35, MT/ 0.0, 0.0, MAT1, MT1, 0, NG] CONT
        repeat [i=1]:
          [MAT, 35, MT/ 0.0, 0.0, NG1[i], IG1[i], NG1[i], IG[i] /
              {COV[i,j]}{j=1 to NG1[i]}] LIST
        until IG[i] == NG
    (/subsection[k])
endfor
SEND
"""
