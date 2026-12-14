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

ENDF_RECIPE_MF5 = """
# MF5 recipe for an ERRORR fission spectrum covariance tape (file)
# prepared using NJOY2016 (ITAPE=-12, mfcov=35).
# MF5/MT is used to specify the group fission spectrum whose covariances
# are given in MF35/MT.

# var MAT:      Material number
# var MT:       Reaction number (18)
# var EFMEAN:   Incident energy (eV) of the spectrum (efmean of the
#               ERRORR input)
# var NG:       Number of energy groups
# var CHI[i]:   Fraction of the spectrum in the i-th group

[MAT, 5, MT/ 0.0, EFMEAN, 0, 0, NG, 0 /
  {CHI[i]}{i=1 to NG}] LIST
SEND
"""
