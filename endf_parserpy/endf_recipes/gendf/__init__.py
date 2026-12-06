from ..utils import defdic

# GENDF tapes of the NJOY2016 module GROUPR (GAMINR tapes: flavor gamendf)
from .endf_recipe_mf0_mt0 import ENDF_RECIPE_MF0_MT0
from .endf_recipe_mf1_mt451 import ENDF_RECIPE_MF1_MT451
from .endf_recipe_vector import vector_recipe
from .endf_recipe_mf5 import ENDF_RECIPE_MF5_MT18, ENDF_RECIPE_MF5_MT455
from .endf_recipe_matrix import matrix_recipe

# the MF numbers that GROUPR writes: cross sections (MF3, MF12, MF13),
# spectra (MF5) and transfer matrices (MF6, MF16, MF21 to MF26)
VECTOR_MF = (3, 12, 13)
MATRIX_MF = (6, 16, 21, 22, 23, 24, 25, 26)

endf_recipe_dictionary = {}
defdic(endf_recipe_dictionary, (0, 0), ENDF_RECIPE_MF0_MT0)
defdic(endf_recipe_dictionary, (1, 451), ENDF_RECIPE_MF1_MT451)
for _mf in VECTOR_MF:
    defdic(endf_recipe_dictionary, (_mf,), vector_recipe(_mf))
defdic(endf_recipe_dictionary, (5, 18), ENDF_RECIPE_MF5_MT18)
defdic(endf_recipe_dictionary, (5, 455), ENDF_RECIPE_MF5_MT455)
for _mf in MATRIX_MF:
    defdic(endf_recipe_dictionary, (_mf,), matrix_recipe(_mf))
