from ..utils import defdic

# GENDF tapes of the NJOY2016 module GAMINR (photo-atomic data)
from .endf_recipe_mf0_mt0 import ENDF_RECIPE_MF0_MT0
from .endf_recipe_mf1_mt451 import ENDF_RECIPE_MF1_MT451
from .endf_recipe_mf23 import ENDF_RECIPE_MF23
from .endf_recipe_mf26 import ENDF_RECIPE_MF26

endf_recipe_dictionary = {}
defdic(endf_recipe_dictionary, (0, 0), ENDF_RECIPE_MF0_MT0)
defdic(endf_recipe_dictionary, (1, 451), ENDF_RECIPE_MF1_MT451)
defdic(endf_recipe_dictionary, (23,), ENDF_RECIPE_MF23)
defdic(endf_recipe_dictionary, (26,), ENDF_RECIPE_MF26)
