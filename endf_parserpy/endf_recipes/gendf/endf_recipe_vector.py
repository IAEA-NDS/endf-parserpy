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

_VECTOR_RECIPE = """
# Recipe of a section of MF3 group cross sections ("vectors") on a GENDF
# tape (file) prepared by the NJOY2016 module GROUPR: cross sections,
# ratio quantities and nuclide production. (MF12 and MF13: see
# _PHOTON_VECTOR_RECIPE below.) Layout as in the NJOY2016 manual, GROUPR, section 8.17
# "GENDF Output", and in groupr.f90 (subroutines groupr and displa).
#
# The HEAD record is followed by one LIST record per incident energy group
# written. GROUPR does not write the groups below the threshold of the
# reaction, above the highest energy of the evaluation, or whose values are
# all zero; it always writes the record of the last group (IG = NGI), which
# ends the section. MF3 has no constant-spectrum records (IG = 0,
# IG2LO = 0): GROUPR sets econst = 0 for mfd = 3 (subroutine init).
#
# Two kinds of records, told apart by reading ahead the value of NG2:
#   NG2 = 2  cross section:   FLUX(NL,NZ), SIGMA(NL,NZ)
#   NG2 = 3  ratio quantity:  FLUX(NL,NZ), RATIO(NL,NZ), SIGMA(NL,NZ)
# GROUPR writes ratio quantities with NG2 = 3 in every record of the
# section (displa), e.g. MT251 (mu-bar), MT252 (xi), MT253 (gamma),
# MT452, MT455, MT456 (nu-bar); all other sections have NG2 = 2. No list
# of MT numbers is used: the data decide.
#
# Indices (all continuous, starting at 1):
#   i   record of the section, i = 1 to the number of records; the
#       incident energy group of record i is IG[i]; its energy bounds are
#       EGN[IG[i]] and EGN[IG[i]+1] of MF1/MT451 (GROUPR numbers the groups
#       in the order of increasing energy)
#   iz  sigma zero SIGZ[iz] of MF1/MT451, iz = 1 to NZ
#   il  Legendre order il-1 (flux moments and Legendre components),
#       il = 1 to NL
# A group not written has no record: the user finds the record of group g
# by IG[i] = g (the values of a group not written are zero).
#
# The values after the flux are divided by the flux of the same Legendre
# order and sigma zero (displa): SIGMA and RATIO are group-averaged
# quantities. For MT301, MT443 and MT444, SIGMA is the KERMA factor or the
# damage energy production cross section (eV-b); for MT258 the average
# lethargy and for MT259 the average inverse velocity.

# var MAT:     Material number
# var MT:      Reaction number
# var ZA:      ZA = (1000.0 * Z) + A = ZA number
# var IZAM:    Product of a nuclide production (input mfd = 1zzzaaam to
#              4zzzaaam, written as MF3): ZA*10 + isomer flag (zzzaaam),
#              or ZZZAAA.SSS (ZA and level number) with input card 9a,
#              -1 for fission products (mfd = 40000000); 0.0 otherwise
# var NL:      Number of Legendre orders
# var NZ:      Number of sigma zero values of the section (1 or NZ of
#              MF1/MT451)
# var LRFLAG:  LR flag of the reaction in MF3 of the evaluation
# var NGI:     Number of groups of the incident particle
# var TEMPIN:  Temperature in Kelvin, the same in every record
# var IG[i]:   Incident energy group of record i
# var NG2[i]:  Number of positions of record i: 2 cross section, 3 ratio
# var IG2LO[i]: Index of the lowest nonzero position written by GROUPR
#              (no meaning for these sections)
# var FLUX[i,iz,il]:  Group flux (weighting function, moment il-1)
# var SIGMA[i,iz,il]: Group cross section (barn)
# var RATIO[i,iz,il]: Ratio quantity (only NG2[i] = 3)

[MAT, {mf}, MT/ ZA, IZAM, NL, NZ, LRFLAG, NGI] HEAD
repeat [i=1]:
    if NG2[i] == 3 [lookahead=1]:
        [MAT, {mf}, MT/ TEMPIN, 0.0, NG2[i], IG2LO[i], NL*NZ*3, IG[i]/
            {{{{FLUX[i,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}}
            {{{{RATIO[i,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}}
            {{{{SIGMA[i,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}} ] LIST
    else:
        [MAT, {mf}, MT/ TEMPIN, 0.0, NG2[i], IG2LO[i], NL*NZ*2, IG[i]/
            {{{{FLUX[i,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}}
            {{{{SIGMA[i,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}} ] LIST
    endif
until IG[i] == NGI
SEND
"""


_PHOTON_VECTOR_RECIPE = """
# Recipe of a section of photon production cross sections on a GENDF tape
# (file) prepared by the NJOY2016 module GROUPR: MF12 (from the photon
# yields of MF12 of the evaluation, input mfd=12) and MF13 (from MF13,
# mfd=13). Layout as in groupr.f90 (subroutines groupr, displa, getff).
#
# The loop over the production records reads the header of the next
# record ahead (`while ... [lookahead=1]`): their number is not on the
# tape; the loop runs while the record is a production record (IG2LO = 0)
# and may have no iterations.
#
# As for the transfer matrices (see the recipe of MF6), GROUPR treats the
# photons of fission and radiative capture (MT18, MT19, MT102) with a
# constant spectrum below an energy econst (low incident energies):
#
# 1. Spectrum record (IG = 0), at most one, before the group records
#    (e.g. O-16 MF12/MT102 of the test files: NG2 = 1, one value).
# 2. Production records (IG2LO = 0, NG2 = 2), one per incident group
#    below econst: FLUX(NL,NZ), PROD(NL,NZ).
# 3. Cross section records: FLUX(NL,NZ), SIGMA(NL,NZ) (NG2 = 2).
# The last group (IG = NGI) is always written and ends the section.
#
# Indices (all continuous, starting at 1): k production record, incident
# group IGPROD[k]; i cross section record, incident group IG[i]; j
# position in the spectrum record; iz sigma zero; il Legendre order il-1.
# Group bounds: EGN of MF1/MT451. SIGMA and PROD are divided by the flux:
# photon production cross sections (barn).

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
# var NG2SPEC: Number of values of the spectrum record
# var IG2LOSPEC: IG2LO field of the spectrum record
# var SPEC[j,iz,il]: Values of the spectrum record
# var IGPROD[k]: Incident group of production record k
# var IG2LOPROD[k]: 0, the IG2LO field of production record k
# var FLUXPROD[k,iz,il]: Flux of group IGPROD[k]
# var PROD[k,iz,il]: Production cross section of group IGPROD[k]
# The cross section records have IG2LO > 0; the condition before their
# loop is written `IG2LO[1] > 0`, so that it is false when the dictionary
# has no such records (writing).
# var IG[i]:   Incident group of cross section record i
# var IG2LO[i]: IG2LO field of record i (no meaning for cross sections)
# var FLUX[i,iz,il]: Flux of group IG[i]
# var SIGMA[i,iz,il]: Photon production cross section of group IG[i]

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
        [MAT, {mf}, MT/ TEMPIN, 0.0, 2, IG2LO[i], NL*NZ*2, IG[i]/
            {{{{FLUX[i,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}}
            {{{{SIGMA[i,iz,il]}}{{il=1 to NL}}}}{{iz=1 to NZ}} ] LIST
    until IG[i] == NGI
endif
SEND
"""


def vector_recipe(mf):
    """Return the recipe of the cross section sections of one MF number:
    MF3 (with ratio quantities), MF12 and MF13 (with the constant-spectrum
    records of the photons of fission and capture)."""
    if mf == 3:
        return _VECTOR_RECIPE.format(mf=mf)
    return _PHOTON_VECTOR_RECIPE.format(mf=mf)
