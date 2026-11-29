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

# The tape structure of the flavor (see endf_parserpy.utils.tape_structure),
# as the NJOY2016 module GROUPR writes its tapes:
# - the sections come in the order of the input cards, not in ascending
#   order (the loop over the reactions in subroutine groupr, which reads a
#   card `mfd mtd` for each section);
# - a section MF/MT may occur several times in a material: GROUPR writes
#   the production of each product nuclide as an MF3 section with the MT
#   of the reaction (mfh=3 for mfd>=10000000), and maps mfd=8 to MF6,
#   mfd=17 and 18 to MF16 and mfd=31-36 to MF21-26;
# - MF1/MT451 ends without SEND record, directly with the FEND record
#   (call afend after the LIST record of the section); every other
#   section ends with its SEND record (call asend), and there is no other
#   FEND record; every material ends with its MEND record (call amend) and
#   the tape with the TEND record (call atend);
# - NJOY writes the columns 1-66 of the end records blank.
# A material is returned as the list of its sections (material_form).
TAPE_STRUCTURE = {
    "mf_order": "free",
    "mt_order": "free",
    "repeat": True,
    "fend": False,
    "mf": {1: {"fend": True}},
    "section": {(1, 451): {"send": False}},
    "material_form": "list",
    "end_record_fill": "blank",
}
