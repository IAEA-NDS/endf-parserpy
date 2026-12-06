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
