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
# MF40 tapes of NJOY2016.80 (LANL; IZAP, LFS and IZAM1 may be 0, one
# product per reaction) and those of NJOY2016-IAEA/NDS, which give the
# product of each section (IZAM, IZAP, LFS) and allow several products
# per reaction, as checked with the tapes of the NJOY2016.80 test
# problems.

ENDF_RECIPE_MF40 = """
# MF40 recipe for an ERRORR radionuclide production covariance tape (file)
# prepared using NJOY2016 (ITAPE=-14, mfcov=40).
# MF40/MT is used to specify the group averaged covariance matrices of the
# production cross section of a product (MF3/MT with the same IZAM, IZAP,
# LFS); a reaction MT with several products has one MF40 section per
# product, one after the other (parse it with material_form="list").
# IZAP, LFS and IZAM1 may be 0 on a tape with a single product per
# reaction (one isomer), as written by other NJOY versions; such a tape
# can be parsed in either form.

# var MAT:   Material number
# var MT:    Reaction number
# var ZA:    ZA = (1000.0 * Z) + A = ZA number
# var IZAM:  Product, copied from C2 of the GENDF section of the product:
#            ZA*10+LFS, ZZZAAA.SSS or -1 (fission products)
# var IZAP:  ZA of the product
# var LFS:   Level number of the product
# var NK:    Number of subsections
# var subsection/*/IZAM1:     Product of the second reaction (as IZAM);
#                             0 for an MF3 cross section
# var subsection/*/MAT1:      MAT number of the second reaction (0: MAT)
# var subsection/*/MT1:       MT number of the second reaction
# var subsection/*/NG:        Number of energy groups
# var subsection/*/NG1[i]:    Number of consecutive groups given in row i
# var subsection/*/IG1[i]:    First group (column) given in row i
# var subsection/*/IG[i]:     Group (row) of row i
# var subsection/*/COV[i,j]:  Covariance between the group IG[i] of this
#                             product and the group IG1[i]+j-1 of the
#                             second reaction

[MAT, 40, MT/ ZA, IZAM, IZAP, LFS, 0, NK] HEAD
for k=1 to NK:
    (subsection[k])
        [MAT, 40, MT/ 0.0, IZAM1, MAT1, MT1, 0, NG] CONT
        repeat [i=1]:
          [MAT, 40, MT/ 0.0, 0.0, NG1[i], IG1[i], NG1[i], IG[i] /
              {COV[i,j]}{j=1 to NG1[i]}] LIST
        until IG[i] == NG
    (/subsection[k])
endfor
SEND
"""
