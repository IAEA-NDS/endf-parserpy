############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2024/05/12
# Last modified:   2026/12/05
# License:         MIT
# Copyright (c) 2024-2026 International Atomic Energy Agency (IAEA)
#
############################################################


def _find_parent_dict(varname, vardict):
    curdict = vardict
    while varname not in curdict and "__up" in curdict:
        curdict = curdict["__up"]
    if varname not in curdict:
        raise TypeError(f"{varname} not found in dictionary hierarchy")
    return curdict


def _register_getter(name, vardict, funcname, params):
    if params is not None and not callable(name):
        raise TypeError("func must be a callable with parameters " + ", ".join(params))
    basic_ops = vardict.setdefault("__basic_ops", {})
    basic_ops[funcname] = name


def _get_getter(name, vardict):
    pardict = _find_parent_dict("__basic_ops", vardict)
    basic_ops = pardict["__basic_ops"]
    return basic_ops[name]


def register_numeric_field_getter(func, vardict):
    _register_getter(
        func, vardict, "numeric_field_getter", ("node", "idx", "dtype", "lookahead")
    )


def get_numeric_field_getter(vardict):
    return _get_getter("numeric_field_getter", vardict)


def register_text_field_getter(func, vardict):
    _register_getter(
        func, vardict, "text_field_getter", ("node", "start", "length", "lookahead")
    )


def get_text_field_getter(vardict):
    return _get_getter("text_field_getter", vardict)


def register_custom_int_field_getter(func, vardict):
    _register_getter(
        func,
        vardict,
        "custom_int_field_getter",
        ("node", "start", "length", "lookahead"),
    )


def get_custom_int_field_getter(vardict):
    return _get_getter("custom_int_field_getter", vardict)


def register_record_body_func(func, vardict):
    _register_getter(func, vardict, "record_body_func", ("template", "vardict"))


def get_record_body_func(vardict):
    # optional, None if not registered: code to be executed before the
    # body of a TAB1, TAB2 or LIST record is read
    pardict = _find_parent_dict("__basic_ops", vardict)
    return pardict["__basic_ops"].get("record_body_func")


def register_list_bulk_form(form, vardict):
    """Register the bulk form of the reading of the bodies of LIST records
    (an object as :class:`~endf_parserpy.compiler.endf2cpp_aux.ListBulkForm`).

    Without a registered form, the bodies are only read in the per-field
    form, see :func:`get_list_bulk_form`.
    """
    _register_getter(form, vardict, "list_bulk_form", None)


def get_list_bulk_form(vardict):
    # optional, None if not registered
    pardict = _find_parent_dict("__basic_ops", vardict)
    return pardict["__basic_ops"].get("list_bulk_form")


def get_list_bulk_recorder(vardict):
    """Return the recorder of the bulk pass of the body of a LIST record, or
    None outside of it.

    For its bulk form, the body of a LIST record is generated a second
    time, with a copy of the vardict that holds the recorder under the key
    ``__list_bulk_body`` (see
    :meth:`~endf_parserpy.compiler.endf2cpp_aux.ListBulkForm.generate`).
    In this pass, the field getter and the reading of a line of the
    parsing mode take the values and lines from the decoded body, and the
    assignment code reports the stores of the values (container, kind,
    indices) and the elements of the body to the recorder, as the
    assignments are reported to the layout recorder.
    """
    curdict = vardict
    while True:
        if "__list_bulk_body" in curdict:
            return curdict["__list_bulk_body"]
        if "__up" not in curdict:
            return None
        curdict = curdict["__up"]


def register_custom_int_row_binder(func, vardict):
    _register_getter(
        func,
        vardict,
        "custom_int_row_binder",
        ("node", "count", "lookahead"),
    )


def get_custom_int_row_binder(vardict):
    # optional, None if not registered
    pardict = _find_parent_dict("__basic_ops", vardict)
    return pardict["__basic_ops"].get("custom_int_row_binder")


def register_counter_field_getter(func, vardict):
    _register_getter(
        func, vardict, "counter_field_getter", ("node", "idx", "lookahead")
    )


def get_counter_field_getter(vardict):
    return _get_getter("counter_field_getter", vardict)


def register_tab1_body_getter(func, vardict):
    _register_getter(
        func, vardict, "tab1_body_getter", ("xvar", "yvar", "nr", "np", "lookahead")
    )


def get_tab1_body_getter(vardict):
    return _get_getter("tab1_body_getter", vardict)


def register_tab2_body_getter(func, vardict):
    _register_getter(func, vardict, "tab2_body_getter", ("nr", "lookahead"))


def get_tab2_body_getter(vardict):
    return _get_getter("tab2_body_getter", vardict)


def register_prepare_line_func(func, vardict):
    _register_getter(func, vardict, "prepare_line_func", ("lookahead",))


def get_prepare_line_func(vardict):
    return _get_getter("prepare_line_func", vardict)


def register_send_line_func(func, vardict):
    _register_getter(func, vardict, "send_func", ("lookahead",))


def get_send_line_func(vardict):
    return _get_getter("send_func", vardict)


def register_finalize_line_func(func, vardict):
    _register_getter(func, vardict, "finalize_line_func", ("lookahead",))


def get_finalize_line_func(vardict):
    return _get_getter("finalize_line_func", vardict)


def register_prepare_line_tape_func(func, vardict):
    _register_getter(func, vardict, "prepare_line_tape", tuple())


def get_prepare_line_tape_func(vardict):
    return _get_getter("prepare_line_tape", vardict)


def register_finalize_line_tape_func(func, vardict):
    _register_getter(func, vardict, "finalize_line_tape", tuple())


def get_finalize_line_tape_func(vardict):
    return _get_getter("finalize_line_tape", vardict)


def register_prepare_section_func(func, vardict):
    _register_getter(func, vardict, "prepare_section_func", ("vartok", "vardict"))


def get_prepare_section_func(vardict):
    return _get_getter("prepare_section_func", vardict)


def register_finalize_section_func(func, vardict):
    _register_getter(func, vardict, "finalize_section_func", ("vartok", "vardict"))


def get_finalize_section_func(vardict):
    return _get_getter("finalize_section_func", vardict)


def register_lookahead_tellg_statement(statement, vardict):
    basic_ops = vardict.setdefault("__basic_ops", {})
    basic_ops["lookahead_tellg_statement"] = statement


def get_lookahead_tellg_statement(vardict):
    pardict = _find_parent_dict("__basic_ops", vardict)
    basic_ops = pardict["__basic_ops"]
    return basic_ops["lookahead_tellg_statement"]


def register_lookahead_seekg_statement(statement, vardict):
    basic_ops = vardict.setdefault("__basic_ops", {})
    basic_ops["lookahead_seekg_statement"] = statement


def get_lookahead_seekg_statement(vardict):
    pardict = _find_parent_dict("__basic_ops", vardict)
    basic_ops = pardict["__basic_ops"]
    return basic_ops["lookahead_seekg_statement"]


def register_generate_expr_validation_func(func, vardict):
    _register_getter(
        func,
        vardict,
        "generate_expr_validation_func",
        ("actual_value", "node", "vardict"),
    )


def get_generate_expr_validation_func(vardict):
    return _get_getter("generate_expr_validation_func", vardict)


def register_lookahead_presence_check(func, vardict):
    """Register a function that generates the C++ expression telling
    whether a variable read in a lookahead is actually available.

    The function receives the variable token and returns a string with
    a boolean C++ expression. Only the code generator for writing
    registers such a function; in the absence of a registered function,
    a variable assigned in a lookahead is always considered read.
    Otherwise, a scalar assigned in a lookahead is marked as read and an
    element of an array is stored (and thus contained) only if the
    expression is true.
    """
    _register_getter(func, vardict, "lookahead_presence_check", ("vartok",))


def get_lookahead_presence_check(vardict):
    """Return the registered presence check or None if there is none."""
    curdict = vardict
    while True:
        basic_ops = curdict.get("__basic_ops", {})
        if "lookahead_presence_check" in basic_ops:
            return basic_ops["lookahead_presence_check"]
        if "__up" not in curdict:
            return None
        curdict = curdict["__up"]


def register_nested_element_hook(func, vardict):
    """Register a function that returns code to be executed where the
    code for parsing creates an element of a nested array (before the
    loop that fills it), called with the variable token and the index
    expressions of the element, and with the keyword arguments ``site``
    (the node of the field whose assignment creates the element, or
    ``None``), ``placement`` (the node where the returned code is placed:
    the field itself or a loop before which the element is prepared) and
    ``vardict``.

    Without a registered function, no such code is generated, see
    :func:`get_nested_element_hook`.
    """
    _register_getter(func, vardict, "nested_element_hook", ("vartok", "indices"))


def get_nested_element_hook(vardict):
    """Return the registered function for elements of nested arrays or
    ``None``."""
    curdict = vardict
    while True:
        basic_ops = curdict.get("__basic_ops", {})
        if "nested_element_hook" in basic_ops:
            return basic_ops["nested_element_hook"]
        if "__up" not in curdict:
            return None
        curdict = curdict["__up"]


def register_condition_from_dictionary(func, vardict):
    """Register the function that generates the values of the variables
    of the condition of a lookahead statement (``if ... [lookahead=n]``,
    ``while ... [lookahead=n]``) taken from the dictionary.

    The code generator for writing registers such a function: the
    condition is then evaluated with these values, without a lookahead,
    as in EndfParserPy. The function receives the variables of the
    condition (see ``condition_variables`` in cpp_varops_query.py) and
    the scope, and returns the code that determines the values and a
    dict with the C++ expressions of the value and of its availability
    for the key of each variable (``condition_variable_key``). Without a
    registered function (reading), the records of the lookahead are
    read, see :func:`get_condition_from_dictionary`.
    """
    _register_getter(
        func, vardict, "condition_from_dictionary", ("variables", "vardict")
    )


def get_condition_from_dictionary(vardict):
    """Return the function registered with
    :func:`register_condition_from_dictionary` or None (reading)."""
    curdict = vardict
    while True:
        basic_ops = curdict.get("__basic_ops", {})
        if "condition_from_dictionary" in basic_ops:
            return basic_ops["condition_from_dictionary"]
        if "__up" not in curdict:
            return None
        curdict = curdict["__up"]


def register_lookahead_catch_clause(clause, vardict):
    """Register the exception declaration of the catch clause around
    the evaluation of a lookahead, e.g. ``const std::exception& e``.

    Without a registered clause, only ``std::out_of_range`` exceptions
    are caught, see :func:`get_lookahead_catch_clause`.
    """
    basic_ops = vardict.setdefault("__basic_ops", {})
    basic_ops["lookahead_catch_clause"] = clause


def register_lookahead_without_unit_limit(vardict):
    """Register that a lookahead has no limit of record units once it is
    counted at run time (writing: the condition is evaluated with the
    data of the dictionary, as in EndfParserPy), see
    lookahead_management.py."""
    basic_ops = vardict.setdefault("__basic_ops", {})
    basic_ops["lookahead_without_unit_limit"] = True


def lookahead_without_unit_limit(vardict):
    """Whether :func:`register_lookahead_without_unit_limit` was called
    for the mode (False by default: reading)."""
    curdict = vardict
    while True:
        basic_ops = curdict.get("__basic_ops", {})
        if "lookahead_without_unit_limit" in basic_ops:
            return basic_ops["lookahead_without_unit_limit"]
        if "__up" not in curdict:
            return False
        curdict = curdict["__up"]


def get_lookahead_catch_clause(vardict):
    """Return the registered catch clause for lookaheads or the default
    ``const std::out_of_range& e``."""
    curdict = vardict
    while True:
        basic_ops = curdict.get("__basic_ops", {})
        if "lookahead_catch_clause" in basic_ops:
            return basic_ops["lookahead_catch_clause"]
        if "__up" not in curdict:
            return "const std::out_of_range& e"
        curdict = curdict["__up"]


def register_layout_recorder(recorder, vardict):
    """Register an object that records the result layout of a recipe.

    The code generator for parsing reports to the recorder every
    assignment of a variable with the C++ container chosen for it, every
    creation of elements of nested arrays and of regular blocks before a
    loop, and the
    variables stored in the result dictionary of each section, see
    :mod:`endf_parserpy.compiler.recipe_layout`. Recording does not
    change the generated code.
    """
    basic_ops = vardict.setdefault("__basic_ops", {})
    basic_ops["layout_recorder"] = recorder


def get_layout_recorder(vardict):
    """Return the registered layout recorder or None if there is none."""
    curdict = vardict
    while True:
        basic_ops = curdict.get("__basic_ops", {})
        if "layout_recorder" in basic_ops:
            return basic_ops["layout_recorder"]
        if "__up" not in curdict:
            return None
        curdict = curdict["__up"]


def register_unused_arrays(names, vardict):
    """Register the names of variables with indices whose values need not
    be stored in the C++ variables (writing), see
    :mod:`endf_parserpy.compiler.unused_arrays`."""
    basic_ops = vardict.setdefault("__basic_ops", {})
    basic_ops["unused_arrays"] = frozenset(names)


def get_unused_arrays(vardict):
    """Return the registered names of unused arrays (empty if none)."""
    curdict = vardict
    while True:
        basic_ops = curdict.get("__basic_ops", {})
        if "unused_arrays" in basic_ops:
            return basic_ops["unused_arrays"]
        if "__up" not in curdict:
            return frozenset()
        curdict = curdict["__up"]
