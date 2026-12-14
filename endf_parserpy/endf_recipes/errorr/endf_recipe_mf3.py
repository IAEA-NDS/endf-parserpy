###################################################################
#
# Author(s):       Daniel L. Aldama, Georg Schnabel
# Email:           dlopezaldama@gmail.com, g.schnabel@iaea.org
# Creation date:   2025/05/21
# Last modified:   2026/12/14
# License:         MIT
# Copyright (c) 2025-2026 International Atomic Energy Agency (IAEA)
#
###################################################################

# Compatibility (D. L. Aldama, 2026/12/14): this recipe reads the MF3
# sections of the ERRORR tapes of NJOY2016.80 (LANL) and those of
# NJOY2016-IAEA/NDS with its extensions (MT291-299 of mfcov=34, one
# section per product on ITAPE=-14 tapes).

ENDF_RECIPE_MF3 = """
# MF3 recipe for an ERRORR covariance tape (file) prepared using NJOY2016
# MF3/MT  is used to specify the group averaged cross sections.

# var MAT:     Material number
# var MT:      Reaction number according to ENDF convention
# var ZA:      ZA = (1000.0 * Z) + A = ZA number
#              Z ... charge number of material
#              A ... mass number of material
# var IZAM:    Product of a radionuclide production tape (ITAPE=-14,
#              mfcov=40), copied from C2 of the GENDF section of the
#              product: ZA*10+LFS, ZZZAAA.SSS or -1 (fission products);
#              0.0 on the other tapes
# var IZAP:    ZA of the product (ITAPE=-14); 0 on the other tapes, and
#              0 is also accepted on a radionuclide production tape with
#              a single product per reaction (one isomer)
# var LFS:     Level number of the product (ITAPE=-14); 0 on the other
#              tapes (and as IZAP above)
# var NG:      Number of energy groups
# var SIG[i]:  Averaged cross section of i-th group in barns (SIG(i), i=1 to NG)

# On a radionuclide production tape (ITAPE=-14) a reaction MT with several
# products has one MF3 section per product, one after the other, told
# apart by IZAM, IZAP and LFS (parse it with material_form="list").

# MT291-299: Legendre moments of an ERRORR angular distribution
# covariance tape (ITAPE=-11, mfcov=34) prepared using NJOY2016-IAEA/NDS
# (MT291-299, not used by ENDF-6 nor by NJOY2016):
#   MT291 (MT292): laboratory Legendre moments a_l of the elastic
#                  scattering (of the first inelastic level, MT51),
#                  weighted with sigma*phi (legord > 1 or il0 > 0)
#   MT295 (MT296): Legendre components sigma*a_l (barns) of the
#                  differential cross section of the elastic scattering
#                  (of the first inelastic level), weighted with phi
#                  (il0 = 2)
# One LIST record per Legendre order l, from LMIN to LEGORD; LMIN = 0
# (a_0 = 1, sigma*a_0 = sigma) with il0 = 2, otherwise LMIN = 1.
# C2 of these LIST records is zero (0.0?: a zero and a desired number).
# MT251 (MT254), the mu-bar a_1, is a single LIST as the other MTs.

# var LMIN:      Lowest Legendre order given (0 or 1)
# var LEGORD:    Highest Legendre order given (legord of the ERRORR input)
# var NG:        Number of energy groups
# var AL[l,i]:   Legendre moment of order l in the i-th group
#                (a_l for MT291-292, sigma*a_l in barns for MT295-296)

if MT >= 291 and MT <= 299:
    [MAT, 3, MT/ ZA, 0.0?, LMIN, LEGORD, NG, 0 /
      {AL[LMIN,i]}{i=1 to NG}] LIST
    for l=LMIN+1 to LEGORD:
        [MAT, 3, MT/ ZA, 0.0?, l, LEGORD, NG, 0 /
          {AL[l,i]}{i=1 to NG}] LIST
    endfor
else:
    [MAT, 3, MT/ ZA, IZAM, IZAP, LFS, NG, 0 /
      {SIG[i]}{i=1 to NG}] LIST
endif
SEND
"""
