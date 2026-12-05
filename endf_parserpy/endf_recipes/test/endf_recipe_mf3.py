############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2026/10/12
# Last modified:   2026/12/05
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################


# These recipes compare variables in if-conditions, where a variable
# may not have been read when the condition is evaluated. Such a
# comparison is false, whichever side of the relation the variable
# is on. The recipes can be used to check that the Python and the
# C++ parser agree on this.


# B is only read if S==1 and appears on the left of the relation
ENDF_RECIPE_MF3_MT1 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
[MAT,MF,MT/ 0.0, 0.0, A, S, 0, 0] CONT
if S == 1:
    [MAT,MF,MT/ 0.0, 0.0, B, 0, 0, 0] CONT
endif
if B != A:
    [MAT,MF,MT/ 0.0, 0.0, 1, 0, 0, 0] CONT
else:
    [MAT,MF,MT/ 0.0, 0.0, 2, 0, 0, 0] CONT
endif
SEND
"""


# the same with B on the right of the relation
ENDF_RECIPE_MF3_MT2 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
[MAT,MF,MT/ 0.0, 0.0, A, S, 0, 0] CONT
if S == 1:
    [MAT,MF,MT/ 0.0, 0.0, B, 0, 0, 0] CONT
endif
if A != B:
    [MAT,MF,MT/ 0.0, 0.0, 1, 0, 0, 0] CONT
else:
    [MAT,MF,MT/ 0.0, 0.0, 2, 0, 0, 0] CONT
endif
SEND
"""


# a constant on the left and a variable on the right of the relation
# (cf. MF1/MT4 with the variable on the left)
ENDF_RECIPE_MF3_MT3 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if 2 != NX [lookahead=1]:
    [MAT,MF,MT/ 0.0, 0.0, 0, 0, NX, 0/ {X[i]}{i=1 to NX} ] LIST
else:
    [MAT,MF,MT/ 0.0, 0.0, 0, 0, 2, 0/ Y[1], Y[2] ] LIST
endif
SEND
"""


# An element of an array in the if-condition of a lookahead, where the
# array is assigned in the records of the if-branch. When a dictionary
# without the array is written, the comparison must be false, so that
# the branch is skipped, as for a scalar (MF3/MT9): EndfParserPy
# evaluates the condition with the dictionary, and the C++ writer fills
# the missing array with default values within the lookahead.

# a float array, compared with != (the default -99999.9 differs from 0)
ENDF_RECIPE_MF3_MT4 = """
[MAT,MF,MT/ ZA, AWR, 0, 0, N, 0] HEAD
if X[1] != 0 [lookahead=1]:
    for i=1 to N:
        [MAT,MF,MT/ X[i], 0.0, 0, 0, 0, 0] CONT
    endfor
endif
SEND
"""


# an integer array, compared with != (the default -99999 differs from 0)
ENDF_RECIPE_MF3_MT5 = """
[MAT,MF,MT/ ZA, AWR, 0, 0, N, 0] HEAD
if X[1] != 0 [lookahead=1]:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, X[i], 0, 0, 0] CONT
    endfor
endif
SEND
"""


# a float array, compared with < (the default -99999.9 is below 0)
ENDF_RECIPE_MF3_MT6 = """
[MAT,MF,MT/ ZA, AWR, 0, 0, N, 0] HEAD
if X[1] < 0 [lookahead=1]:
    for i=1 to N:
        [MAT,MF,MT/ X[i], 0.0, 0, 0, 0, 0] CONT
    endfor
endif
SEND
"""


# an integer array, compared with < (the default -99999 is below 0)
ENDF_RECIPE_MF3_MT7 = """
[MAT,MF,MT/ ZA, AWR, 0, 0, N, 0] HEAD
if X[1] < 0 [lookahead=1]:
    for i=1 to N:
        [MAT,MF,MT/ 0.0, 0.0, X[i], 0, 0, 0] CONT
    endfor
endif
SEND
"""


# a two-dimensional array of a regular block of the C++ parser
ENDF_RECIPE_MF3_MT8 = """
[MAT,MF,MT/ ZA, AWR, 0, 0, N, M] HEAD
if X[1,1] != 0 [lookahead=1]:
    for i=1 to N:
        for j=1 to M:
            [MAT,MF,MT/ X[i,j], 0.0, 0, 0, 0, 0] CONT
        endfor
    endfor
endif
SEND
"""


# a scalar, for comparison (counted as read only if present in the
# dictionary since 14d8a71, cf. MF1/MT4)
ENDF_RECIPE_MF3_MT9 = """
[MAT,MF,MT/ ZA, AWR, 0, 0, 0, 0] HEAD
if Y != 0 [lookahead=1]:
    [MAT,MF,MT/ Y, 0.0, 0, 0, 0, 0] CONT
endif
SEND
"""


# float variables compared with all relations, also with the number on
# the left; the C++ parser lacked >, <= and >= for float values
ENDF_RECIPE_MF3_MT10 = """
[MAT,MF,MT/ X, Y, 0, 0, 0, 0] HEAD
if 7.0 == X:
    [MAT,MF,MT/ 0.0, 0.0, H, 0, 0, 0] CONT
elif X > Y:
    [MAT,MF,MT/ 0.0, 0.0, A, 0, 0, 0] CONT
elif X >= 2.0:
    [MAT,MF,MT/ 0.0, 0.0, B, 0, 0, 0] CONT
elif 0.5 < X:
    [MAT,MF,MT/ 0.0, 0.0, C, 0, 0, 0] CONT
elif X <= -1.0:
    [MAT,MF,MT/ 0.0, 0.0, D, 0, 0, 0] CONT
elif 0.0 >= X and -0.5 <= X and 1.0 != X:
    [MAT,MF,MT/ 0.0, 0.0, E, 0, 0, 0] CONT
else:
    [MAT,MF,MT/ 0.0, 0.0, G, 0, 0, 0] CONT
endif
SEND
"""


# a float variable compared with > in the condition of a lookahead
ENDF_RECIPE_MF3_MT11 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if Z > 0.5 [lookahead=1]:
    [MAT,MF,MT/ Z, 0.0, 0, 0, 0, 0] CONT
else:
    [MAT,MF,MT/ W, 0.0, 0, 0, 0, 0] CONT
endif
SEND
"""


# The condition uses B, read before the statement only if S > 0, and in
# the branch beyond the record unit of the lookahead: when reading, it is
# true only if B has been read before (see "Conditions with a lookahead"
# in the guide); when writing, B is taken from the dictionary otherwise.
ENDF_RECIPE_MF3_MT12 = """
[MAT,MF,MT/ 0.0, 0.0, S, 0, 0, 0] HEAD
if S > 0:
    [MAT,MF,MT/ 0.0, 0.0, B, 0, 0, 0] CONT
endif
if B > 0 [lookahead=1]:
    [MAT,MF,MT/ 0.0, 0.0, A, 0, 0, 0] CONT
    [MAT,MF,MT/ 0.0, 0.0, B, 0, 0, 0] CONT
endif
SEND
"""


# an element of an array whose index is a variable read in the same
# record, after the condition
ENDF_RECIPE_MF3_MT13 = """
[MAT,MF,MT/ 0.0, 0.0, 0, 0, 0, 0] HEAD
if X[N] > 0 [lookahead=2]:
    [MAT,MF,MT/ 0.0, 0.0, 0, 0, N, 0/ {X[i]}{i=1 to N} ] LIST
endif
SEND
"""
