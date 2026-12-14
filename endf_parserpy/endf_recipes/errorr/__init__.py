from copy import deepcopy
from ..utils import defdic

# NJOY ERRORR output tapes
from .endf_recipe_mf0_mt0 import ENDF_RECIPE_MF0_MT0
from .endf_recipe_mf1_mt451 import ENDF_RECIPE_MF1_MT451
from .endf_recipe_mf3 import ENDF_RECIPE_MF3
from .endf_recipe_mf5 import ENDF_RECIPE_MF5
from .endf_recipe_mf33 import ENDF_RECIPE_MF33
from .endf_recipe_mf34 import ENDF_RECIPE_MF34
from .endf_recipe_mf35 import ENDF_RECIPE_MF35
from .endf_recipe_mf40 import ENDF_RECIPE_MF40

endf_recipe_dictionary = {}
defdic(endf_recipe_dictionary, (0, 0), ENDF_RECIPE_MF0_MT0)
defdic(endf_recipe_dictionary, (1, 451), ENDF_RECIPE_MF1_MT451)
defdic(endf_recipe_dictionary, (3,), ENDF_RECIPE_MF3)
defdic(endf_recipe_dictionary, (5,), ENDF_RECIPE_MF5)
defdic(endf_recipe_dictionary, (33,), ENDF_RECIPE_MF33)
defdic(endf_recipe_dictionary, (34,), ENDF_RECIPE_MF34)
defdic(endf_recipe_dictionary, (35,), ENDF_RECIPE_MF35)
defdic(endf_recipe_dictionary, (40,), ENDF_RECIPE_MF40)
