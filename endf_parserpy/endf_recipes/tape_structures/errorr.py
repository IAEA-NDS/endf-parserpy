# The tape structure of the flavor (see endf_parserpy.utils.tape_structure):
# that of ENDF-6, except that on a radionuclide production tape of ERRORR
# (mfcov=40) the MF3 and MF40 sections of a reaction with several products
# repeat the MT, one section per product (such a tape is parsed with
# material_form="list"), and that NJOY writes the end records (SEND, FEND,
# MEND, TEND) with blank columns 1-66
TAPE_STRUCTURE = {
    "mf": {3: {"repeat": True}, 40: {"repeat": True}},
    "end_record_fill": "blank",
}
