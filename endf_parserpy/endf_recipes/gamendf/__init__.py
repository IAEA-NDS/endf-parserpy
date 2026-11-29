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

# The tape structure of the flavor, as GAMINR writes its tapes: the
# sections in the order of its built-in list (mflst/mtlst of gaminr.f90:
# 23/501, 23/502, 26/502, 23/504, 26/504, 23/516, 26/516, 23/522, 23/525;
# ENDF-5: 602 and 621 instead of 522 and 525), i.e. MF23 and MF26
# alternate; no repeated sections; MF1/MT451 without SEND record and
# followed by the only FEND record (call afend); every other section ends
# with its SEND record (call asend); end records written blank.
TAPE_STRUCTURE = {
    "mf_order": "free",
    "mt_order": "free",
    "repeat": False,
    "fend": False,
    "mf": {1: {"fend": True}},
    "section": {(1, 451): {"send": False}},
    "material_form": "list",
    "end_record_fill": "blank",
}
