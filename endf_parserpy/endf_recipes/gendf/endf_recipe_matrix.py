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

_MATRIX_RECIPE = """
# Recipe of a section of group-to-group transfer matrices on a GENDF tape
# (file) prepared by the NJOY2016 module GROUPR: MF6 (neutron-neutron,
# input mfd=6 or 8), MF16 (neutron-photon, mfd=16, 17 or 18), MF21 to MF26
# (proton, deuteron, triton, He-3, alpha and residual nucleus production,
# mfd=21-26 or 31-36). Layout as in the NJOY2016 manual, GROUPR, sections
# 8.6 and 8.17, and in groupr.f90 (subroutines groupr, displa and getff).
#
# The loop over the production records reads the header of the next
# record ahead (`while ... [lookahead=1]`): their number is not on the
# tape; the loop runs while the record is a production record (IG2LO = 0)
# and may have no iterations.
#
# Three kinds of LIST records, in this order:
#
# 1. Spectrum record (IG = 0), at most one, before the group records.
#    GROUPR writes it when the spectrum of the secondary particles does
#    not depend on the incident energy below an energy econst: the
#    fission neutrons (MF6/MT18, MT19 from a fission spectrum in MF5) and
#    the photons of fission and radiative capture (MF16/MT18, MT102),
#    i.e. at low incident energies. econst and the number of groups below
#    it are internal to GROUPR and not written. The record holds the
#    spectrum for the secondary groups IG2LOSPEC to IG2LOSPEC+NG2SPEC-1,
#    without a flux.
#
# 2. Production records (IG2LO = 0, NG2 = 2), one per incident group
#    below econst, after the spectrum record: FLUX(NL,NZ), PROD(NL,NZ),
#    the flux of group IGPROD[k] and the corresponding production cross
#    section. The matrix row of group IGPROD[k] is PROD times SPEC:
#        MATRIX(IGPROD[k] -> IG2LOSPEC+j-1) = PROD[k,iz,il] * SPEC[j,iz,il]
#    (the parser does not build it). The loop over these records ends
#    when the next record is not a production record (lookahead: a
#    matrix record, IG2LO > 0, or the SEND record).
#
# 3. Matrix records, one per incident group written: FLUX(NL,NZ),
#    MATRIX(NL,NZ,NG2-1). GROUPR does not write the groups below the
#    threshold, above the highest energy of the evaluation, or whose
#    values are all zero; it always writes the last group (IG = NGI),
#    which ends the section.
#
# Indices (all continuous, starting at 1):
#   k   production record, k = 1 to the number of production records;
#       incident group IGPROD[k]
#   i   matrix record, i = 1 to the number of matrix records; incident
#       group IG[i]
#   j   position in the secondary groups: the secondary group of
#       MATRIX[i,j,..] is IG2LO[i]+j-1 (j = 1 to NG2[i]-1); that of
#       SPEC[j,..] is IG2LOSPEC+j-1 (j = 1 to NG2SPEC)
#   iz  sigma zero SIGZ[iz] of MF1/MT451, iz = 1 to NZ
#   il  Legendre order il-1, il = 1 to NL
# GROUPR numbers the groups in the order of increasing energy; the group
# bounds are EGN (incident and secondary neutrons, charged particles) and
# EGG (secondary photons, MF16) of MF1/MT451. The values after the flux
# are divided by the flux of the same Legendre order and sigma zero
# (displa), i.e. they are group-to-group cross sections (barn); the
# Legendre components are those of the angular distribution without the
# factor (2l+1)/2 (P1/P0 is the mean cosine).

# var MAT:     Material number
# var MT:      Reaction number
# var ZA:      ZA = (1000.0 * Z) + A = ZA number
# var IZAM:    0.0 (see the recipe of MF3)
# var NL:      Number of Legendre orders
# var NZ:      Number of sigma zero values of the section
# var LRFLAG:  LR flag of the reaction in MF3 of the evaluation
# var NGI:     Number of groups of the incident particle
# var TEMPIN:  Temperature in Kelvin, the same in every record
# var IGSPEC:  0, the incident group field of the spectrum record
# var NG2SPEC: Number of secondary groups of the spectrum
# var IG2LOSPEC: First secondary group of the spectrum
# var SPEC[j,iz,il]: Spectrum in secondary group IG2LOSPEC+j-1
# var IGPROD[k]: Incident group of production record k
# var IG2LOPROD[k]: 0, the IG2LO field of production record k (read to
#              tell production records from matrix records)
# var FLUXPROD[k,iz,il]: Flux of group IGPROD[k]
# var PROD[k,iz,il]: Production cross section of group IGPROD[k]
# The records of the last loop have IG2LO > 0 (the first secondary group);
# the condition is written `IG2LO[1] > 0`, not `!= 0`, so that it is false
# when the dictionary has no such records (writing).
# var IG[i]:   Incident group of matrix record i
# var NG2[i]:  Number of positions of matrix record i (1 + number of
#              secondary groups)
# var IG2LO[i]: First secondary group of matrix record i
# var FLUX[i,iz,il]: Flux of group IG[i]
# var MATRIX[i,j,iz,il]: Cross section from group IG[i] to the secondary
#              group IG2LO[i]+j-1

[MAT, {mf}, MT/ ZA, IZAM, NL, NZ, LRFLAG, NGI] HEAD
if IGSPEC == 0 [lookahead=1]:
    [MAT, {mf}, MT/ TEMPIN, 0.0, NG2SPEC, IG2LOSPEC, NL*NZ*NG2SPEC, IGSPEC/
        {{{{{{SPEC[j,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}}}}{{j=1 to NG2SPEC}} ] LIST
endif
while [k=1] IG2LOPROD[k] == 0 [lookahead=1]:
    [MAT, {mf}, MT/ TEMPIN, 0.0, 2, IG2LOPROD[k], NL*NZ*2, IGPROD[k]/
        {{{{FLUXPROD[k,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}}
        {{{{PROD[k,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}} ] LIST
endwhile
if IG2LO[1] > 0 [lookahead=1]:
    repeat [i=1]:
        [MAT, {mf}, MT/ TEMPIN, 0.0, NG2[i], IG2LO[i], NL*NZ*NG2[i], IG[i]/
            {{{{FLUX[i,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}}
            {{{{{{MATRIX[i,j,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}}}}{{j=1 to NG2[i]-1}} ] LIST
    until IG[i] == NGI
endif
SEND
"""


def matrix_recipe(mf):
    """Return the matrix recipe of the sections of one MF number."""
    return _MATRIX_RECIPE.format(mf=mf)
