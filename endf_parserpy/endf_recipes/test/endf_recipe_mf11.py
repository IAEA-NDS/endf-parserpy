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

# Record loops within the records of if ... [lookahead=n]. The
# lookahead reads the first n record units at run time: a HEAD, CONT,
# DIR, TEXT or INTG record counts 1, a LIST, TAB1 or TAB2 record counts
# 2 (header and body). A loop within them stops once they are used up.
# Most recipes have an else branch that reads the same records under
# other names, so that the branch chosen can be seen in the dictionary.
# The variables of the conditions are integers. The recipes can be used
# to check that the Python and the C++ parser agree on this.


# repeat loop whose until condition needs the second record, with
# lookahead=1 (the condition needs only the first one)
ENDF_RECIPE_MF11_MT1 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if K[1] > 0 [lookahead=1]:
    repeat [k=1]:
        [MAT,MF,MT/ 0.0, 0.0, K[k], L[k], 0, 0] CONT
    until L[k] == 1
endif
SEND
"""


# for loop with lookahead=1 and a condition that needs the second
# record, which the lookahead does not read: the condition is false
ENDF_RECIPE_MF11_MT2 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, N, 0] HEAD
if W[2] == 7 [lookahead=1]:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, W[i], 0, 0, 0] CONT
    endfor
else:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, V[i], 0, 0, 0] CONT
    endfor
endif
SEND
"""


# for loop of two records and a record after the loop, lookahead=4:
# T is read for N=0 and N=1; the units are used up at the end of the
# loop for N=2 and at the end of the second iteration for N=3
ENDF_RECIPE_MF11_MT3 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, N, 0] HEAD
if T > 0 [lookahead=4]:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, X[i], 0, 0, 0] CONT
        [MAT,MF,MT/ 0.0, 0.0, Z[i], 0, 0, 0] CONT
    endfor
    [MAT,MF,MT/ 0.0, 0.0, T, 0, 0, 0] CONT
else:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, P[i], 0, 0, 0] CONT
        [MAT,MF,MT/ 0.0, 0.0, Q[i], 0, 0, 0] CONT
    endfor
    [MAT,MF,MT/ 0.0, 0.0, R, 0, 0, 0] CONT
endif
SEND
"""


# the same with lookahead=3: for N=2 the units are used up within the
# second iteration, between its two records
ENDF_RECIPE_MF11_MT4 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, N, 0] HEAD
if T > 0 [lookahead=3]:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, X[i], 0, 0, 0] CONT
        [MAT,MF,MT/ 0.0, 0.0, Z[i], 0, 0, 0] CONT
    endfor
    [MAT,MF,MT/ 0.0, 0.0, T, 0, 0, 0] CONT
else:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, P[i], 0, 0, 0] CONT
        [MAT,MF,MT/ 0.0, 0.0, Q[i], 0, 0, 0] CONT
    endfor
    [MAT,MF,MT/ 0.0, 0.0, R, 0, 0, 0] CONT
endif
SEND
"""


# for loop of a LIST record, lookahead=3: for N=2 the units are used up
# between the header and the body of the second LIST record
ENDF_RECIPE_MF11_MT5 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, N, 0] HEAD
if T > 0 [lookahead=3]:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, 0, 0, NX[i], 0/ {X[i,j]}{j=1 to NX[i]} ] LIST
    endfor
    [MAT,MF,MT/ 0.0, 0.0, T, 0, 0, 0] CONT
else:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, 0, 0, NP[i], 0/ {P[i,j]}{j=1 to NP[i]} ] LIST
    endfor
    [MAT,MF,MT/ 0.0, 0.0, R, 0, 0, 0] CONT
endif
SEND
"""


# repeat loop of two records and a record after the loop, lookahead=4:
# T is read for one iteration; the units are used up at the end of the
# loop for two iterations (the until condition is not evaluated then)
# and at the end of the second iteration for three
ENDF_RECIPE_MF11_MT6 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if T > 0 [lookahead=4]:
    repeat [i=1]:
        [MAT,MF,MT/ 0.0, 0.0, X[i], E[i], 0, 0] CONT
        [MAT,MF,MT/ 0.0, 0.0, Z[i], 0, 0, 0] CONT
    until E[i] == 1
    [MAT,MF,MT/ 0.0, 0.0, T, 0, 0, 0] CONT
else:
    repeat [i=1]:
        [MAT,MF,MT/ 0.0, 0.0, P[i], F[i], 0, 0] CONT
        [MAT,MF,MT/ 0.0, 0.0, Q[i], 0, 0, 0] CONT
    until F[i] == 1
    [MAT,MF,MT/ 0.0, 0.0, R, 0, 0, 0] CONT
endif
SEND
"""


# the same with lookahead=3: for two iterations the units are used up
# within the second iteration, between its two records
ENDF_RECIPE_MF11_MT7 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if T > 0 [lookahead=3]:
    repeat [i=1]:
        [MAT,MF,MT/ 0.0, 0.0, X[i], E[i], 0, 0] CONT
        [MAT,MF,MT/ 0.0, 0.0, Z[i], 0, 0, 0] CONT
    until E[i] == 1
    [MAT,MF,MT/ 0.0, 0.0, T, 0, 0, 0] CONT
else:
    repeat [i=1]:
        [MAT,MF,MT/ 0.0, 0.0, P[i], F[i], 0, 0] CONT
        [MAT,MF,MT/ 0.0, 0.0, Q[i], 0, 0, 0] CONT
    until F[i] == 1
    [MAT,MF,MT/ 0.0, 0.0, R, 0, 0, 0] CONT
endif
SEND
"""


# repeat loop of a LIST record, lookahead=3: for two iterations the
# units are used up between the header and the body of the second LIST
# record
ENDF_RECIPE_MF11_MT8 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if T > 0 [lookahead=3]:
    repeat [i=1]:
        [MAT,MF,MT/ 0.0, 0.0, E[i], 0, NX[i], 0/ {X[i,j]}{j=1 to NX[i]} ] LIST
    until E[i] == 1
    [MAT,MF,MT/ 0.0, 0.0, T, 0, 0, 0] CONT
else:
    repeat [i=1]:
        [MAT,MF,MT/ 0.0, 0.0, F[i], 0, NP[i], 0/ {P[i,j]}{j=1 to NP[i]} ] LIST
    until F[i] == 1
    [MAT,MF,MT/ 0.0, 0.0, R, 0, 0, 0] CONT
endif
SEND
"""


# a record loop within an if clause within the records of the
# lookahead, and an if clause within the loop, lookahead=5: T is read
# if at most one Z is read (or S <= 0)
ENDF_RECIPE_MF11_MT9 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, N, 0] HEAD
if T > 0 [lookahead=5]:
    [MAT,MF,MT/ 0.0, 0.0, S, 0, 0, 0] CONT
    if S > 0:
        for i=1 to N:
            [MAT,MF,MT/ 0.0, 0.0, X[i], 0, 0, 0] CONT
            if X[i] > 0:
                [MAT,MF,MT/ 0.0, 0.0, Z[i], 0, 0, 0] CONT
            endif
        endfor
    endif
    [MAT,MF,MT/ 0.0, 0.0, T, 0, 0, 0] CONT
else:
    [MAT,MF,MT/ 0.0, 0.0, S, 0, 0, 0] CONT
    if S > 0:
        for i=1 to N:
            [MAT,MF,MT/ 0.0, 0.0, P[i], 0, 0, 0] CONT
            if P[i] > 0:
                [MAT,MF,MT/ 0.0, 0.0, Q[i], 0, 0, 0] CONT
            endif
        endfor
    endif
    [MAT,MF,MT/ 0.0, 0.0, R, 0, 0, 0] CONT
endif
SEND
"""


# a lookahead after the records of another lookahead (allowed)
ENDF_RECIPE_MF11_MT10 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if A > 0 [lookahead=1]:
    [MAT,MF,MT/ 0.0, 0.0, A, 0, 0, 0] CONT
    if B > 0 [lookahead=1]:
        [MAT,MF,MT/ 0.0, 0.0, B, 0, 0, 0] CONT
    else:
        [MAT,MF,MT/ 0.0, 0.0, C, 0, 0, 0] CONT
    endif
else:
    [MAT,MF,MT/ 0.0, 0.0, D, 0, 0, 0] CONT
    [MAT,MF,MT/ 0.0, 0.0, G, 0, 0, 0] CONT
endif
SEND
"""


# a lookahead after an if clause whose branches use up the records of
# another lookahead (allowed; counted at run time from the if clause)
ENDF_RECIPE_MF11_MT11 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if A > 0 [lookahead=2]:
    [MAT,MF,MT/ 0.0, 0.0, A, 0, 0, 0] CONT
    if A > 1:
        [MAT,MF,MT/ 0.0, 0.0, X, 0, 0, 0] CONT
    else:
        [MAT,MF,MT/ 0.0, 0.0, Y, 0, 0, 0] CONT
    endif
    if B > 0 [lookahead=1]:
        [MAT,MF,MT/ 0.0, 0.0, B, 0, 0, 0] CONT
    else:
        [MAT,MF,MT/ 0.0, 0.0, C, 0, 0, 0] CONT
    endif
else:
    [MAT,MF,MT/ 0.0, 0.0, D, 0, 0, 0] CONT
    [MAT,MF,MT/ 0.0, 0.0, G, 0, 0, 0] CONT
    [MAT,MF,MT/ 0.0, 0.0, H, 0, 0, 0] CONT
endif
SEND
"""
