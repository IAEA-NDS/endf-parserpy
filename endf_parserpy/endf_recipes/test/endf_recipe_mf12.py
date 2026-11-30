############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2026/11/30
# Last modified:   2026/11/30
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

# The loop while [k=start] condition [lookahead=n]: before each
# iteration, the records of the body are read ahead (the first n record
# units, a LIST, TAB1 or TAB2 record counts 2) and the condition is
# evaluated for the current value of the loop variable; when writing,
# the condition is evaluated with the dictionary. The loop ends when the
# condition is false or an element of an array assigned in the body is
# missing, e.g. at the SEND record. The recipes can be used to check
# that the Python and the C++ parser agree on this.


# CONT records until the SEND record
ENDF_RECIPE_MF12_MT1 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
while [k=1] L[k] > 0 [lookahead=1]:
    [MAT,MF,MT/ 0.0, X[k], L[k], 0, 0, 0] CONT
endwhile
SEND
"""


# two runs of LIST records: the first ends at the first record with
# IGB[k] > 0, which the second reads (the production and the matrix
# records of a GENDF section)
ENDF_RECIPE_MF12_MT2 = """
[MAT,MF,MT/ ZA, AWR, NL, NZ, 0, 0] HEAD
while [k=1] IGA[k] == 0 [lookahead=1]:
    [MAT,MF,MT/ TEMP, 0.0, 2, IGA[k], NL*NZ*2, IGP[k]/
        {{FA[k,iz,il]}{il=1 to NL}}{iz=1 to NZ}
        {{PA[k,iz,il]}{il=1 to NL}}{iz=1 to NZ} ] LIST
endwhile
while [i=1] IGB[i] > 0 [lookahead=1]:
    [MAT,MF,MT/ TEMP, 0.0, NG[i], IGB[i], NL*NZ*NG[i], IG[i]/
        {{{M[i,ig,iz,il]}{il=1 to NL}}{iz=1 to NZ}}{ig=1 to NG[i]} ] LIST
endwhile
SEND
"""


# a body of two records and a condition on both, which needs
# lookahead=2, and two records after the loop, which the lookahead reads
# when the condition is false; the loop variable starts at 0
ENDF_RECIPE_MF12_MT3 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
while [k=0] A[k] > 0 and B[k] < 5 [lookahead=2]:
    [MAT,MF,MT/ 0.0, 0.0, A[k], 0, 0, 0] CONT
    [MAT,MF,MT/ 0.0, 0.0, B[k], 0, 0, 0] CONT
endwhile
[MAT,MF,MT/ 0.0, 0.0, Z, 0, 0, 0] CONT
[MAT,MF,MT/ 0.0, 0.0, Y, 0, 0, 0] CONT
SEND
"""


# a for loop in the body and a while loop in a for loop (two indices);
# the record units of the lookahead are counted at run time from the
# for loop on
ENDF_RECIPE_MF12_MT4 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, N, 0] HEAD
for j=1 to N:
    while [k=1] NP[j,k] > 0 [lookahead=1]:
        [MAT,MF,MT/ 0.0, 0.0, NP[j,k], 0, 0, 0] CONT
        for i=1 to NP[j,k]:
            [MAT,MF,MT/ 0.0, 0.0, Y[j,k,i], 0, 0, 0] CONT
        endfor
    endwhile
    [MAT,MF,MT/ 0.0, 0.0, -1, 0, 0, 0] CONT
endfor
SEND
"""


# a while loop after the records of an if statement with lookahead, and
# an if clause in its body (no else branch)
ENDF_RECIPE_MF12_MT5 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if F > 0 [lookahead=1]:
    [MAT,MF,MT/ 0.0, 0.0, F, 0, 0, 0] CONT
    while [k=1] L[k] > 0 [lookahead=1]:
        [MAT,MF,MT/ 0.0, 0.0, L[k], W[k], 0, 0] CONT
        if W[k] > 0:
            [MAT,MF,MT/ 0.0, 0.0, V[k], 0, 0, 0] CONT
        endif
    endwhile
endif
SEND
"""


# a scalar of the condition read in an if clause before the loop: an
# error if the branch is not taken
ENDF_RECIPE_MF12_MT6 = """
[MAT,MF,MT/ 0.0, 0.0, F, 0, 0, 0] HEAD
if F > 0:
    [MAT,MF,MT/ 0.0, 0.0, S, 0, 0, 0] CONT
endif
while [k=1] L[k] > S [lookahead=1]:
    [MAT,MF,MT/ 0.0, 0.0, L[k], 0, 0, 0] CONT
endwhile
SEND
"""


# a for loop within the records of the lookahead (lookahead=3), which
# are counted at run time from the loop on: the condition needs the
# second record of the loop
ENDF_RECIPE_MF12_MT7 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
while [k=1] N[k] > 0 and Y[k,2] > 0 [lookahead=3]:
    [MAT,MF,MT/ 0.0, 0.0, N[k], 0, 0, 0] CONT
    for i=1 to N[k]:
        [MAT,MF,MT/ 0.0, 0.0, Y[k,i], 0, 0, 0] CONT
    endfor
endwhile
SEND
"""
