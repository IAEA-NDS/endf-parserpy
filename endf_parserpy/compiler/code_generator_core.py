############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2024/05/12
# Last modified:   2026/11/05
# License:         MIT
# Copyright (c) 2024-2026 International Atomic Energy Agency (IAEA)
#
############################################################

from endf_parserpy.recipe_parser import get_recipe_parser
from endf_parserpy.recipe_parser.tree import Tree
from endf_parserpy.recipe_parser.tree import Token
from endf_parserpy.utils.tree_utils import get_child, get_name
from .expr_utils.custom_nodes import VariableToken
from .expr_utils.tree_walkers import (
    transform_nodes,
    transform_nodes_inplace,
)
from .expr_utils.node_trafos import (
    node2str,
    replace_node,
)
from .expr_utils.tree_trafos import (
    reconstruct_endf_line_template,
    contains_variables,
    contains_desired_number,
    contains_potentially_inconsistent_variable,
)
from .expr_utils.equation_utils import (
    get_variables_in_expr,
    get_varassign_from_expr,
)
from . import cpp_primitives as cpp
from .cpp_types import cpp_varops_assign
from .cpp_types.cpp_vartype_handling import remove_redundant_type_checks
from .cpp_types.cpp_type_scalar.auxiliary import init_readflag
from .lookahead_management import (
    init_lookahead_counter,
    remove_lookahead_counter,
    decrease_lookahead_counter,
    in_lookahead,
    should_proceed,
)
from .variable_management import (
    register_abbreviation,
    update_vardict,
    expand_abbreviation,
    register_var,
    unregister_var,
    get_var_types,
    find_parent_dict,
)
from . import cpp_boilerplate
from . import cpp_boilerplate_reading
from . import endf2cpp_aux as aux
from .cpp_types import cpp_varops_query
from .cpp_types.cpp_varops_query import (
    expr2str_shiftidx,
    logical_expr2cppstr,
)
from .node_checks import (
    is_expr,
    is_send,
    is_head_or_cont,
    is_dir,
    is_tab1,
    is_tab2,
    is_list,
    is_text,
    is_intg,
    is_section,
    is_extvar,
    is_textplaceholder,
    is_for_loop,
    is_repeat_loop,
    is_if_clause,
    is_abbreviation,
    is_stop,
)
from .node_aux import (
    simplify_expr_node,
    node_and_kids_to_ParseNode,
)
from .expr_utils.exceptions import (
    ModuloEquationError,
    MultipleVariableOccurrenceError,
    SeveralUnknownVariablesError,
)
from .mode_management import (
    get_numeric_field_getter,
    get_text_field_getter,
    get_tab1_body_getter,
    get_tab2_body_getter,
    get_custom_int_field_getter,
    get_custom_int_row_binder,
    get_record_body_func,
    get_counter_field_getter,
    get_send_line_func,
    get_prepare_line_func,
    get_finalize_line_func,
    get_prepare_line_tape_func,
    get_finalize_line_tape_func,
    get_prepare_section_func,
    get_finalize_section_func,
    get_lookahead_tellg_statement,
    get_lookahead_seekg_statement,
    get_generate_expr_validation_func,
    get_lookahead_catch_clause,
)
from hashlib import md5


def generate_cpp_parse_or_write_fun(
    name,
    endf_recipe,
    mat=None,
    mf=None,
    mt=None,
    parser=None,
    vardict=None,
    fun_header=None,
    fun_footer=None,
    fun_setup=None,
    tree_analysis=None,
):
    if vardict is None:
        raise TypeError("dictionary `vardict` must be provided")
    if parser is None:
        parser = get_recipe_parser()
    if fun_header is None:
        raise TypeError("must provide `fun_header` argument")
    if fun_footer is None:
        raise TypeError("must provide `fun_footer` argument")
    fun_setup = "" if fun_setup is None else fun_setup

    parsetree = parser.parse(endf_recipe)
    parsetree = transform_nodes(parsetree, simplify_expr_node)
    parsetree = transform_nodes_inplace(parsetree, node_and_kids_to_ParseNode)
    if tree_analysis is not None:
        tree_analysis(parsetree, vardict)

    code = generate_code_from_parsetree(parsetree, vardict)

    # must be after traversing the tree because assign_exprstr_to_var
    # populates vardict and type info therein
    vardefs = generate_vardefs(vardict)
    fun_body = get_prepare_section_func(vardict)(None, vardict)
    fun_body += vardefs + fun_setup
    fun_body += get_prepare_line_tape_func(vardict)()
    fun_body += code
    fun_body += get_finalize_line_tape_func(vardict)()
    fun_body += get_finalize_section_func(vardict)(None, vardict)
    fun_body = remove_redundant_type_checks(fun_body)
    fun_body = cpp.indent_code(fun_body, cpp.INDENT)

    code = fun_header + fun_body + fun_footer
    md5_hash_recipe = md5(endf_recipe.encode()).hexdigest()
    md5_header = "\n\n"
    md5_header += "// MD5 hash of ENDF recipe underlying the following function: "
    md5_header += md5_hash_recipe
    md5_header += "\n"
    md5_hash_func = md5(code.encode()).hexdigest()
    md5_header += "// MD5 hash of the following function definition: "
    md5_header += md5_hash_func
    md5_header += "\n"
    return md5_header + code


def _generate_code_for_varassign(
    vartok, node, vardict, valcode, dtype, throw_cpp=False
):
    try:
        vartok, expr = get_varassign_from_expr(vartok, node, vardict)
    except ModuloEquationError as exc:
        if not throw_cpp:
            raise exc
        exprstr = transform_nodes(node, node2str)
        return cpp.throw_runtime_error(
            f"The equation {exprstr}==value cannot be solved "
            + f"for {vartok} because the modulo operator is not "
            + "supported."
        )
    except MultipleVariableOccurrenceError as exc:
        if not throw_cpp:
            raise exc
        special_type = "Scalar" if len(vartok.indices) == 0 else "NestedArray"
        register_var(vartok, dtype, special_type, vardict)
        exprstr = transform_nodes(node, node2str)
        return cpp.throw_runtime_error(
            f"The equation {exprstr}==value cannot be solved "
            + f"for {vartok} because this variable could not "
            + "be isolated."
        )

    cpp_val_tok = Token("VARIABLE", "cpp_val")
    code = ""
    if expr == cpp_val_tok:
        code += cpp_varops_assign.assign_exprstr_to_var(
            vartok, valcode, dtype, vardict, node=node
        )
    else:
        if dtype == float:
            cpp_newval_tok = Token("VARNAME", "cpp_float_val")
        elif dtype == int:
            cpp_newval_tok = Token("VARNAME", "cpp_int_val")
        elif dtype == "intvec":
            cpp_newval_tok = Token("VARNAME", "cpp_intvec")
        elif dtype == "floatvec":
            cpp_newval_tok = Token("VARNAME", "cpp_floatvec")
        else:
            raise NotImplementedError(f"unknown node type {dtype}")
        cpp_newval_tok = VariableToken(cpp_newval_tok, cpp_namespace=True)
        expr = transform_nodes(expr, replace_node, cpp_val_tok, cpp_newval_tok)
        code += cpp_varops_assign.assign_exprstr_to_var(
            cpp_newval_tok,
            valcode,
            dtype,
            vardict,
            node=node,
        )
        exprstr = transform_nodes(
            expr, expr2str_shiftidx, vardict, rawvars=(cpp_newval_tok,)
        )
        # The solution is computed exactly (see `cpp_div`) and converted
        # to the type of the variable. An integer variable requires an
        # integral solution, except within a lookahead: there, the records
        # are only read to decide whether a branch applies, and a field
        # value may well be inconsistent with the branch (as in the Python
        # parser, which does not cast to int in a lookahead).
        if dtype == int and not in_lookahead(vardict):
            exprstr = f"cpp_to_integer({exprstr})"
        elif dtype == int:
            exprstr = f"cpp_round_to_int({exprstr})"
        elif dtype == float:
            exprstr = f"cpp_to_double({exprstr})"
        code += cpp_varops_assign.assign_exprstr_to_var(
            vartok, exprstr, dtype, vardict, node=node
        )
    return code


def _in_loop_of_scope(vardict):
    """Whether the code is inside a loop of the current variable scope.

    The variable of a loop is registered in the scope in which the loop
    occurs while its body is generated; a section opens a new scope, so
    a loop outside of the section does not count.
    """
    for key, vartypes in vardict.items():
        if key.startswith("__"):
            continue
        if any(vartype[0] == "loopvartype" for vartype in vartypes):
            return True
    return False


def _is_scalar_first_read_in_loop(vartok, vardict):
    """Whether a scalar variable is read for the first time in a loop.

    The variable then belongs to the scope of the loop, and the code
    that reads it is executed in every iteration.
    """
    return (
        len(vartok.indices) == 0
        and not vartok.cpp_namespace
        and find_parent_dict(vartok, vardict) is None
        and _in_loop_of_scope(vardict)
    )


def generate_code_for_varassign(node, vardict, valcode, dtype, throw_cpp=False):
    code = ""
    node = transform_nodes_inplace(node, expand_abbreviation, vardict)
    exprstr = transform_nodes(node, node2str)
    variables = get_variables_in_expr(node)

    if len(variables) == 0:
        code += get_generate_expr_validation_func(vardict)(valcode, node, vardict)
        return code

    if aux.count_not_encountered_vars(node, vardict) > 1:
        raise SeveralUnknownVariablesError(
            f"more than one unencountered variables in {exprstr}"
        )

    # only try to solve for variables for which all remaining variables
    # have appeared before in recipe logic
    # NOTE: sorted() is introduced to make the program output
    #       deterministic/reproducible because iteration over
    #       sets is not stable over program runs.
    for v in sorted(variables):
        other_vars = sorted(variables.difference((v,)))
        some_other_unavail = any(
            find_parent_dict(w, vardict) is None for w in other_vars
        )
        if some_other_unavail:
            continue

        if cpp_varops_query.need_read_check(v, vardict, v.indices):
            # variable may read beore so we need to check
            # that at cpp runtime
            did_not_read_cond = aux.did_not_read_var(v, vardict, v.indices)
            assigncode = _generate_code_for_varassign(
                v, node, vardict, valcode, dtype, throw_cpp=throw_cpp
            )
            validation_code = get_generate_expr_validation_func(vardict)(
                valcode, node, vardict
            )
            code += cpp.ifelse(
                condition=did_not_read_cond, code=assigncode, other_code=validation_code
            )
        elif _is_scalar_first_read_in_loop(v, vardict):
            # the first occurrence of a scalar variable in a loop of its
            # scope is executed again in the following iterations, which
            # check the value read before, as in EndfParserPy
            assigncode = _generate_code_for_varassign(
                v, node, vardict, valcode, dtype, throw_cpp=throw_cpp
            )
            did_not_read_cond = aux.did_not_read_var(v, vardict, v.indices)
            validation_code = get_generate_expr_validation_func(vardict)(
                valcode, node, vardict
            )
            code += cpp.ifelse(
                condition=did_not_read_cond, code=assigncode, other_code=validation_code
            )
        else:
            # no possibility that variable has been read in beore
            # hence no checks necessary
            code += _generate_code_for_varassign(
                v, node, vardict, valcode, dtype, throw_cpp=throw_cpp
            )
    return code


def generate_vardefs(vardict, save_state=False):
    code = cpp.comment("variable declarations")
    for vartok in tuple(vardict.keys()):
        dtype = vardict[vartok]
        if vartok.startswith("__"):
            continue
        code += cpp_varops_assign.define_var(vartok, vardict, save_state=save_state)
    return code


def generate_code_from_parsetree(node, vardict):
    if not should_proceed(vardict):
        return ""

    if is_send(node):
        return generate_code_for_send(node, vardict)
    elif is_head_or_cont(node):
        decrease_lookahead_counter(vardict)
        return generate_code_for_cont(node, vardict)
    elif is_dir(node):
        decrease_lookahead_counter(vardict)
        return generate_code_for_dir(node, vardict)
    elif is_tab1(node):
        decrease_lookahead_counter(vardict)
        return generate_code_for_tab1(node, vardict)
    elif is_tab2(node):
        decrease_lookahead_counter(vardict)
        return generate_code_for_tab2(node, vardict)
    elif is_list(node):
        decrease_lookahead_counter(vardict)
        return generate_code_for_list(node, vardict)
    elif is_text(node):
        decrease_lookahead_counter(vardict)
        return generate_code_for_text(node, vardict)
    elif is_intg(node):
        decrease_lookahead_counter(vardict)
        return generate_code_for_intg(node, vardict)
    elif is_abbreviation(node):
        register_abbreviation(node, vardict)
    elif is_for_loop(node):
        return generate_code_for_loop(node, vardict)
    elif is_repeat_loop(node):
        return generate_code_for_repeat_loop(node, vardict)
    elif is_if_clause(node):
        return generate_code_for_if_clause(node, vardict)
    elif is_section(node):
        return generate_code_for_section(node, vardict)
    elif is_stop(node):
        return generate_code_for_stop(node, vardict)

    code = ""
    if isinstance(node, Tree):
        for child in node.children:
            code += generate_code_from_parsetree(child, vardict)
    return code


def new_section_scope(sectok, vardict):
    """Return the variable dictionary for the scope of a section.

    The section token is stored under the key ``__section`` (keys
    beginning with ``__`` do not denote variables), so that the path of
    sections leading to a scope can be determined, see
    :func:`get_section_path`.
    """
    return {"__up": vardict, "__section": sectok}


def get_section_path(vardict):
    """Return the tokens of the sections enclosing a scope (outermost first)."""
    path = []
    curdict = vardict
    while curdict is not None:
        sectok = curdict.get("__section", None)
        if sectok is not None:
            path.append(sectok)
        curdict = curdict.get("__up", None)
    return tuple(reversed(path))


def _generate_code_for_section(sectok, section_body, vardict, parsefun):
    pardict = vardict
    vardict = new_section_scope(sectok, pardict)
    body_code = parsefun(section_body, vardict)
    vardef_code = generate_vardefs(vardict)
    code = cpp.comment(f"open section {sectok}")
    inner_code = get_prepare_section_func(vardict)(sectok, vardict)
    inner_code += vardef_code
    inner_code += body_code
    inner_code += get_finalize_section_func(vardict)(sectok, vardict)
    code += cpp.block(inner_code)
    vardict = pardict
    return code


def generate_code_for_section(node, vardict):
    section_head = get_child(node, "section_head")
    section_body = get_child(node, "section_body")
    extvarname = get_child(section_head, "extvarname")
    sectok = VariableToken(extvarname)
    code = _generate_code_for_section(
        sectok, section_body, vardict, generate_code_from_parsetree
    )
    return code


def generate_code_for_loop(node, vardict):
    for_head = get_child(node, "for_head")
    for_body = get_child(node, "for_body")
    loopvar_node = get_child(for_head, "VARNAME")
    start_expr_node = get_child(get_child(for_head, "for_start"), "expr").children[0]
    stop_expr_node = get_child(get_child(for_head, "for_stop"), "expr").children[0]
    parsefun = generate_code_from_parsetree
    code = _generate_code_for_loop(
        node, vardict, parsefun, for_body, loopvar_node, start_expr_node, stop_expr_node
    )
    return code


def _branch_vardict(vardict):
    # each branch of an if-clause gets its own copy of the abbreviations,
    # so that an abbreviation defined (or redefined) in a branch is not
    # visible after the if-clause
    new_vardict = vardict.copy()
    if "__abbrevs" in new_vardict:
        new_vardict["__abbrevs"] = dict(new_vardict["__abbrevs"])
    return new_vardict


def generate_code_for_if_clause(node, vardict):
    add_vardict = {}
    if_statement = get_child(node, "if_statement")
    elif_statements = [c for c in node.children if get_name(c) == "elif_statement"]
    else_statement = get_child(node, "else_statement", nofail=True)
    code = cpp.concat(
        [
            cpp.comment("evaluate if-elif-else clause"),
            cpp.open_block(),
            cpp.statement("bool cpp_found_match = false", indent=cpp.INDENT),
        ]
    )
    new_vardict = _branch_vardict(vardict)
    if_statement_code = generate_code_for_if_statement(if_statement, new_vardict)
    update_vardict(add_vardict, new_vardict)
    code += cpp.indent_code(if_statement_code, cpp.INDENT)
    for elif_statement in elif_statements:
        new_vardict = _branch_vardict(vardict)
        code += cpp.indent_code(
            code=cpp.pureif(
                condition="! cpp_found_match",
                code=generate_code_for_if_statement(elif_statement, new_vardict),
            ),
            indent=cpp.INDENT,
        )
        update_vardict(add_vardict, new_vardict)
    if else_statement is not None:
        else_code = get_child(else_statement, "if_body")
        new_vardict = _branch_vardict(vardict)
        code += cpp.indent_code(
            cpp.pureif(
                condition="! cpp_found_match",
                code=generate_code_from_parsetree(else_code, new_vardict),
            )
        )
        update_vardict(add_vardict, new_vardict)

    code += cpp.close_block()
    update_vardict(vardict, add_vardict)
    return code


def generate_code_for_if_statement(node, vardict):
    if_head = get_child(node, "if_head")
    if_body = get_child(node, "if_body")
    lookahead_option = get_child(node, "lookahead_option", nofail=True)
    if in_lookahead(vardict) or lookahead_option is not None:
        if in_lookahead(vardict) and lookahead_option is not None:
            raise TypeError("nested lookahead is not possible")
        orig_vardict = vardict
        vardict = orig_vardict.copy()

    if lookahead_option is not None:
        la_expr = get_child(lookahead_option, "expr")
        la_expr_str = transform_nodes(la_expr.children[0], node2str)
        la_steps = int(la_expr_str)
        init_lookahead_counter(la_steps, vardict)

    code = ""
    if in_lookahead(vardict):
        code = cpp.concat(
            [
                cpp.comment("if statement evaluation with lookahead"),
                cpp.open_block(),
                cpp.indent_code(get_lookahead_tellg_statement(vardict)),
            ]
        )

        la_body_code = generate_code_from_parsetree(if_body, vardict)
        logical_expr_str = logical_expr2cppstr(if_head, vardict)
        vardef_code = generate_vardefs(vardict, save_state=True)
        code += cpp.indent_code(
            cpp.block(
                cpp.concat(
                    [
                        vardef_code,
                        cpp.trycatch(
                            la_body_code,
                            get_lookahead_catch_clause(vardict),
                            cpp.comment("// accept failure in lookahead"),
                        ),
                        cpp.pureif(
                            condition=logical_expr_str,
                            code=cpp.statement("cpp_found_match = true"),
                        ),
                        get_lookahead_seekg_statement(vardict),
                    ]
                )
            )
        )
        if lookahead_option is not None:
            remove_lookahead_counter(vardict)
            vardict = orig_vardict
        code += cpp.indent_code(
            cpp.pureif(
                condition="cpp_found_match",
                code=generate_code_from_parsetree(if_body, vardict),
            )
        )
        code += cpp.close_block()
    else:
        logical_expr_str = logical_expr2cppstr(if_head, vardict)
        code += cpp.pureif(
            condition=logical_expr_str,
            code=cpp.concat(
                [
                    cpp.comment("if statement evaluation"),
                    cpp.statement("cpp_found_match = true"),
                    generate_code_from_parsetree(if_body, vardict),
                ]
            ),
        )

    code = cpp.pureif(condition="! cpp_found_match", code=code)
    return code


def generate_code_from_record_fields(node, vardict, skip=None, ofs=0):
    code = ""
    num_failures = 0
    expr_list = [c for c in node.children if is_expr(c)]
    indexed_children = list(enumerate(expr_list))
    throw_cpp = False
    while len(indexed_children) > 0:
        indexed_child = indexed_children.pop(0)
        idx, child = indexed_child
        idx += ofs
        if not is_expr(child):
            continue
        if skip is not None and idx in skip:
            continue
        dtype = float if idx < 2 else int
        valcode, addcode = get_numeric_field_getter(vardict)(child, idx, dtype, vardict)
        try:
            new_assigncode = generate_code_for_varassign(
                child, vardict, valcode, dtype, throw_cpp=throw_cpp
            )
            code += addcode
            code += new_assigncode
        except (ModuloEquationError, MultipleVariableOccurrenceError) as exc:
            indexed_children.append(indexed_child)
            num_failures += 1
            if num_failures > 15:
                throw_cpp = True
        except SeveralUnknownVariablesError as exc:
            indexed_children.append(indexed_child)
            num_failures += 1
            if num_failures > 10:
                raise exc
    return code


def generate_code_for_text(node, vardict):
    template = reconstruct_endf_line_template(node)
    code = aux.define_current_template(template)
    code += get_prepare_line_func(vardict)(vardict)
    text_fields = get_child(node, "text_fields")
    tphs = [v for v in text_fields.children if is_textplaceholder(v)]
    # the text fields fill the 66 text columns: a single field without a
    # length spans all of them, otherwise the lengths must add up to 66
    txtlens = [get_child(tph, "TEXTLENGTH", nofail=True) for tph in tphs]
    if len(tphs) > 1 and any(txtlen is None for txtlen in txtlens):
        raise TypeError("several textplaceholder must have TEXTLENGTH")
    if txtlens[0] is not None and sum(int(t) for t in txtlens) != 66:
        raise TypeError(
            "the lengths of the text fields of a TEXT record must add up to 66, "
            + f"but add up to {sum(int(t) for t in txtlens)}"
        )
    ofs = 0
    for i, tph in enumerate(tphs):
        v = get_child(tph, "extvarname", nofail=True)
        txtlen = txtlens[i]
        if v is None:
            if txtlen is None:
                raise TypeError("somthing strange happened")
            ofs += int(txtlen)
            continue
        length = int(txtlen) if txtlen is not None else 66
        vartok = VariableToken(v)
        dtype = str
        valcode, addcode = get_text_field_getter(vardict)(
            v, ofs, length, vardict, pad=txtlen is None
        )
        code += addcode
        code += generate_code_for_varassign(vartok, vardict, valcode, dtype)
        ofs += length
    code += get_finalize_line_func(vardict)(vardict)
    return code


def generate_code_for_intg(node, vardict):
    ndigit_expr = get_child(get_child(node, "ndigit_expr"), "expr")
    ndigit_exprstr = transform_nodes(ndigit_expr, expr2str_shiftidx, vardict)
    intg_fields = get_child(node, "intg_fields")
    intg_fields_kids = [f for f in intg_fields.children if is_expr(f)]
    ii_expr = intg_fields_kids[0]
    jj_expr = intg_fields_kids[1]
    kij_expr = intg_fields_kids[2]

    template = reconstruct_endf_line_template(node)
    code = aux.define_current_template(template)
    code += get_prepare_line_func(vardict)(vardict)
    code += cpp.statement(f"int cpp_ndigit = {ndigit_exprstr}")
    code += cpp.pureif(
        cpp.logical_or(["cpp_ndigit < 2", "cpp_ndigit > 6"]),
        cpp.throw_runtime_error("invalid NDIGIT (must be between 2 and 6)"),
    )
    val_ii, addcode = get_custom_int_field_getter(vardict)(ii_expr, 0, 5, vardict)
    code += addcode
    val_jj, addcode = get_custom_int_field_getter(vardict)(jj_expr, 5, 5, vardict)
    code += addcode

    code += generate_code_for_varassign(ii_expr, vardict, val_ii, int)
    code += generate_code_for_varassign(jj_expr, vardict, val_jj, int)
    code += cpp.statement("int cpp_step = cpp_ndigit + 1")
    code += cpp.statement("int cpp_start")
    code += cpp.ifelse(
        "cpp_ndigit <= 5",
        cpp.statement("cpp_start = 11"),
        cpp.statement("cpp_start = 10"),
    )
    # number of KIJ values for each NDIGIT according to ENDF-102
    code += cpp.statement(
        "int cpp_end = cpp_start + cpp_intg_num_values(cpp_ndigit) * cpp_step"
    )
    # the vector cpp_intvec of the function is reused for each record, so
    # that its memory is only allocated again after the values were moved
    # to a variable (rows of a regular block are copied)
    code += cpp.statement("cpp_intvec.clear()")
    code += cpp.statement("cpp_intvec.reserve(cpp_intg_num_values(cpp_ndigit))")
    code += cpp.statement("int elpos = 0")
    # If available (writing), the values of the row are retrieved once
    # before the loop over the fields rather than once per field
    getter_kwargs = {}
    row_binder = get_custom_int_row_binder(vardict)
    if row_binder is not None:
        count = "(cpp_end - cpp_start + cpp_step - 1) / cpp_step"
        rowvar, addcode = row_binder(kij_expr, count, vardict)
        if rowvar is not None:
            code += addcode
            getter_kwargs["row"] = rowvar
    code += cpp.line(
        "for (int cpp_i = cpp_start; cpp_i < cpp_end; cpp_i += cpp_step) {"
    )
    valcode, addcode = get_custom_int_field_getter(vardict)(
        kij_expr, "cpp_i", "cpp_step", vardict, idx="elpos", **getter_kwargs
    )
    code += addcode
    code += cpp.statement(f"cpp_intvec.push_back({valcode})", cpp.INDENT)
    code += cpp.statement("elpos++", cpp.INDENT)
    code += cpp.close_block()
    # the values are moved to the variable (rows of a block are copied)
    code += generate_code_for_varassign(
        kij_expr, vardict, "std::move(cpp_intvec)", "intvec"
    )
    code += get_finalize_line_func(vardict)(vardict)
    return cpp.open_block() + cpp.indent_code(code, cpp.INDENT) + cpp.close_block()


def _record_body_code(template, vardict):
    body_func = get_record_body_func(vardict)
    if body_func is None:
        return ""
    return body_func(template, vardict)


def generate_code_for_send(node, vardict):
    code = get_send_line_func(vardict)(vardict)
    code += get_finalize_line_func(vardict)(vardict)
    return code


def generate_code_for_cont(node, vardict):
    template = reconstruct_endf_line_template(node)
    code = aux.define_current_template(template)
    code += get_prepare_line_func(vardict)(vardict)
    code += cpp.comment("read CONT record")
    record_fields = get_child(node, "record_fields")
    code += generate_code_from_record_fields(record_fields, vardict)
    code += get_finalize_line_func(vardict)(vardict)
    return code


def generate_code_for_dir(node, vardict):
    template = reconstruct_endf_line_template(node)
    code = aux.define_current_template(template)
    code += cpp.comment("read TEXT record")
    code += get_prepare_line_func(vardict)(vardict)
    record_fields = get_child(node, "dir_fields")
    code += generate_code_from_record_fields(record_fields, vardict, skip=(0, 1), ofs=2)
    code += get_finalize_line_func(vardict)(vardict)
    return code


def generate_code_for_tab1(node, vardict):
    code = ""
    template = reconstruct_endf_line_template(node)
    code += aux.define_current_template(template)
    tab1_fields = get_child(node, "tab1_fields")
    table_name = get_child(node, "table_name", nofail=True)
    record_fields = get_child(tab1_fields, "record_fields")
    tab1_def = get_child(tab1_fields, "tab1_def")

    code += cpp.comment("read TAB1 record")
    code += get_prepare_line_func(vardict)(vardict)
    code += generate_code_from_record_fields(record_fields, vardict, skip=(4, 5))

    if not should_proceed(vardict):
        return code
    # reading the tab body counts as one lookahead step
    decrease_lookahead_counter(vardict)

    sectok = None
    if table_name is not None:
        sectok = VariableToken(get_child(table_name, "extvarname"))

    colnodes = [v for v in tab1_def.children if is_extvar(v)]
    assert len(colnodes) == 2
    xvar = VariableToken(colnodes[0])
    yvar = VariableToken(colnodes[1])
    INTvar = VariableToken(Token("VARNAME", "INT"))
    NBTvar = VariableToken(Token("VARNAME", "NBT"))
    nr_vartok = VariableToken(Token("VARNAME", "cpp_nr_val"), cpp_namespace=True)
    np_vartok = VariableToken(Token("VARNAME", "cpp_np_val"), cpp_namespace=True)

    inner_code = ""
    if sectok is not None:
        vardict = new_section_scope(sectok, vardict)
        inner_code += get_prepare_section_func(vardict)(sectok, vardict)

    nr_val, addcode = get_counter_field_getter(vardict)(INTvar, 4, vardict)
    inner_code += addcode
    inner_code += cpp.statement(f"cpp_nr_val = {nr_val}")
    np_val, addcode = get_counter_field_getter(vardict)(xvar, 5, vardict)
    inner_code += addcode
    inner_code += cpp.statement(f"cpp_np_val = {np_val}")

    # we are done with the first control record line of the tab1 record
    inner_code += get_finalize_line_func(vardict)(vardict)
    inner_code += _record_body_code(template, vardict)

    # NOTE: the prepare line call is/should be handled by the code returned by get_tab1_body_getter
    tabdata, addcode = get_tab1_body_getter(vardict)(
        xvar, yvar, nr_vartok, np_vartok, vardict
    )
    inner_code += addcode

    # each member of tab_body is used by exactly one assignment or
    # validation statement, so its content can be moved instead of copied
    assigncode = cpp.statement(f"Tab1Body tab_body = {tabdata}")
    assigncode += generate_code_for_varassign(
        xvar, vardict, "std::move(tab_body.X)", "floatvec"
    )
    assigncode += generate_code_for_varassign(
        yvar, vardict, "std::move(tab_body.Y)", "floatvec"
    )
    assigncode += generate_code_for_varassign(
        INTvar, vardict, "std::move(tab_body.INT)", "intvec"
    )
    assigncode += generate_code_for_varassign(
        NBTvar, vardict, "std::move(tab_body.NBT)", "intvec"
    )
    assigncode = cpp.block(assigncode)

    if sectok is not None:
        vardefs = generate_vardefs(vardict)
        inner_code += vardefs + assigncode
        inner_code += get_finalize_line_func(vardict)(vardict)
        inner_code += get_finalize_section_func(vardict)(sectok, vardict)
        code += cpp.block(inner_code)
    else:
        inner_code += assigncode
        inner_code += get_finalize_line_func(vardict)(vardict)
        code += inner_code
    return code


def generate_code_for_tab2(node, vardict):
    code = ""
    template = reconstruct_endf_line_template(node)
    code += aux.define_current_template(template)
    tab2_fields = get_child(node, "tab2_fields")
    table_name = get_child(node, "table_name", nofail=True)
    record_fields = get_child(tab2_fields, "record_fields")

    code += cpp.comment("read TAB2 record")
    code += get_prepare_line_func(vardict)(vardict)
    code += generate_code_from_record_fields(record_fields, vardict, skip=(4,))

    if not should_proceed(vardict):
        return code
    # reading the tab body counts as one lookahead step
    decrease_lookahead_counter(vardict)

    sectok = None
    if table_name is not None:
        sectok = VariableToken(get_child(table_name, "extvarname"))

    INTvar = VariableToken(Token("VARNAME", "INT"))
    NBTvar = VariableToken(Token("VARNAME", "NBT"))
    nr_vartok = VariableToken(Token("VARNAME", "cpp_nr_val"), cpp_namespace=True)

    inner_code = ""
    if sectok is not None:
        vardict = new_section_scope(sectok, vardict)
        inner_code += get_prepare_section_func(vardict)(sectok, vardict)

    nr_val, addcode = get_counter_field_getter(vardict)(INTvar, 4, vardict)
    inner_code += addcode
    inner_code += cpp.statement(f"cpp_nr_val = {nr_val}")

    # we are done with the first control record line of the tab2 record
    inner_code += get_finalize_line_func(vardict)(vardict)
    inner_code += _record_body_code(template, vardict)

    # NOTE: the prepare line call is/should be handled by the code returned by get_tab1_body_getter
    tabdata, addcode = get_tab2_body_getter(vardict)(nr_vartok, vardict)
    inner_code += addcode

    # each member of tab_body is used by exactly one assignment or
    # validation statement, so its content can be moved instead of copied
    assigncode = cpp.statement(f"Tab2Body tab_body = {tabdata}")
    assigncode += generate_code_for_varassign(
        INTvar, vardict, "std::move(tab_body.INT)", "intvec"
    )
    assigncode += generate_code_for_varassign(
        NBTvar, vardict, "std::move(tab_body.NBT)", "intvec"
    )
    assigncode = cpp.block(assigncode)

    if sectok is not None:
        vardefs = generate_vardefs(vardict)
        inner_code += vardefs + assigncode
        inner_code += get_finalize_line_func(vardict)(vardict)
        inner_code += get_finalize_section_func(vardict)(sectok, vardict)
        code += cpp.block(inner_code)
    else:
        inner_code += assigncode
        inner_code += get_finalize_line_func(vardict)(vardict)
        code += inner_code
    return code


def generate_code_for_list(node, vardict):
    template = reconstruct_endf_line_template(node)
    code = ""
    code += aux.define_current_template(template)
    record_fields = get_child(node, "record_fields")

    code += get_prepare_line_func(vardict)(vardict)
    code += cpp.comment("read LIST record")
    code += generate_code_from_record_fields(record_fields, vardict)
    npl_node = get_child(record_fields, "expr", idx=4)
    npl_val, addcode = get_numeric_field_getter(vardict)(npl_node, 4, int, vardict)
    code += addcode
    code += get_finalize_line_func(vardict)(vardict)

    if not should_proceed(vardict):
        return code
    # reading the list body is considered as one lookahead step
    decrease_lookahead_counter(vardict)

    list_name_node = get_child(node, "list_name", nofail=True)
    list_body_node = get_child(node, "list_body")
    sectok = None
    if list_name_node is not None:
        sectok = VariableToken(get_child(list_name_node, "extvarname"))
        vardict = new_section_scope(sectok, vardict)

    lbr = aux.ListBodyRecorder
    icode = _record_body_code(template, vardict)
    # the bulk form of the mode, if any, is generated first, in a pass
    # with a copy of the scope that leaves no trace (as the lookahead of
    # an if-statement), then the per-field form
    bulk = lbr.generate_bulk_form(list_body_node, vardict, generate_code_for_list_body)
    loop_code = lbr.start_list_body_loop(npl_val, vardict)
    list_body_code = generate_code_for_list_body(list_body_node, vardict)
    loop_code += lbr.indent(list_body_code)
    loop_code += lbr.finish_list_body_loop(vardict)
    icode += lbr.select_form(loop_code, bulk, list_body_node, vardict, npl_val=npl_val)

    if sectok is not None:
        vardefs = generate_vardefs(vardict)
        inner_code = get_prepare_section_func(vardict)(sectok, vardict)
        inner_code += vardefs + icode
        inner_code += get_finalize_section_func(vardict)(sectok, vardict)
        code += cpp.block(inner_code)
    else:
        code += icode
    return code


def _classify_list_element(node, vardict):
    """How an element of the body of a LIST record is read.

    Returns ``("literal", None)`` for an element without variables, whose
    value is only checked, ``("assign", vartok)`` for an element that is
    a variable not encountered before, which is assigned the value
    without a check (see :func:`generate_code_for_varassign`), and
    ``("other", reason)`` for any other element (a variable that may have
    been read before, a scalar read in a loop, an expression). To be
    called before the code of the element is generated.
    """
    node = transform_nodes(node, expand_abbreviation, vardict)
    variables = get_variables_in_expr(node)
    if len(variables) == 0:
        return ("literal", None)
    if len(variables) > 1:
        return ("other", "several variables")
    v = next(iter(variables))
    if cpp_varops_query.need_read_check(v, vardict, v.indices):
        return ("other", "variable assigned or checked")
    if _is_scalar_first_read_in_loop(v, vardict):
        return ("other", "scalar read in a loop")
    try:
        _, expr = get_varassign_from_expr(v, node, vardict)
    except Exception:  # noqa: BLE001 (not solvable: any reason)
        return ("other", "expression")
    if expr != Token("VARIABLE", "cpp_val"):
        return ("other", "expression")
    return ("assign", v)


def generate_code_for_list_body(node, vardict):
    # the recorder of the bulk pass of the body (see ListBulkForm), None
    # otherwise
    recorder = aux.ListBodyRecorder.recorder(vardict)
    lbr = aux.ListBodyRecorder
    code = cpp.comment("read LIST body")
    for child in node.children:
        child_name = get_name(child)
        if child_name == "expr":
            current_value, addcode = lbr.get_element(child, vardict)
            if recorder is not None:
                recorder.start_element(child, _classify_list_element(child, vardict))
            code += addcode
            element_code = generate_code_for_varassign(
                child, vardict, current_value, float
            )
            if recorder is not None:
                recorder.finish_element(child, element_code)
            code += element_code
            code += lbr.update_counters_and_line(vardict)
        elif child_name == "list_loop":
            code += generate_code_for_list_loop(child, vardict)
        elif child_name == "LINEPADDING":
            raise NotImplementedError("LINEPADDING not implemented")
    return code


def generate_code_for_list_loop(node, vardict):
    for_head = get_child(node, "list_for_head")
    for_body = get_child(node, "list_body")
    loopvar_node = get_child(for_head, "VARNAME")
    start_expr_node = get_child(get_child(for_head, "for_start"), "expr").children[0]
    stop_expr_node = get_child(get_child(for_head, "for_stop"), "expr").children[0]
    parsefun = generate_code_for_list_body
    code = _generate_code_for_loop(
        node, vardict, parsefun, for_body, loopvar_node, start_expr_node, stop_expr_node
    )
    return code


def _loop_bound_code(expr_node, vardict):
    # A loop bound must be an integer; the value of an expression with
    # arithmetic may be an exact fraction or a double (see `cpp_to_integer`).
    code = transform_nodes(expr_node, expr2str_shiftidx, vardict)
    if isinstance(expr_node, Tree):
        code = f"cpp_to_integer({code})"
    return code


def _generate_code_for_loop(
    node, vardict, parsefun, for_body, loopvar_node, start_expr_node, stop_expr_node
):
    start_expr_node = transform_nodes(start_expr_node, expand_abbreviation, vardict)
    stop_expr_node = transform_nodes(stop_expr_node, expand_abbreviation, vardict)
    start_expr_str = _loop_bound_code(start_expr_node, vardict)
    stop_expr_str = _loop_bound_code(stop_expr_node, vardict)
    loopvar = VariableToken(loopvar_node)
    if loopvar in vardict:
        raise TypeError(f"variable {loopvar} already declared")

    register_var(loopvar, "loopvartype", "Scalar", vardict, track_read=False)
    cpp_loopvar = cpp_varops_query.get_cpp_varname(loopvar, vardict)

    code = cpp.indent_code(
        rf"""
    for (int {cpp_loopvar} = {start_expr_str};
       {cpp_loopvar} <= {stop_expr_str}; {cpp_loopvar}++) {{
    """,
        -4,
    )
    readflag = init_readflag(loopvar, val=True)
    code += cpp.indent_code(readflag)
    # the bounds as evaluated by the loop, for the setup code of the loop
    # (e.g. the reservation of arrays filled in the loop), its variable and
    # the read flag of the variable declared at the start of an iteration
    node.loop_bounds = (start_expr_str, stop_expr_str)
    node.loop_variable = cpp_loopvar
    node.loop_readflag = readflag
    body_code = parsefun(for_body, vardict)
    code += cpp.indent_code(body_code)
    code += cpp.close_block()
    unregister_var(loopvar, vardict)
    # add code propagated upward from downstream nodes; the setup code
    # follows all other code before the loop, so that it is executed
    # right before the bounds are evaluated by the loop
    code = node.precode + node.loop_setup + code
    return code


def generate_code_for_repeat_loop(node, vardict):
    repeat_head = get_child(node, "repeat_head")
    repeat_body = get_child(node, "repeat_body")
    repeat_tail = get_child(node, "repeat_tail")
    until_cond = get_child(repeat_tail, "if_head")
    until_lookahead = get_child(repeat_tail, "lookahead_option", nofail=True)

    varassign = get_child(repeat_head, "repeat_varassign")
    loopvar_node = get_child(varassign, "VARNAME")
    start_expr_node = get_child(varassign, "expr")

    start_expr_node = transform_nodes(start_expr_node, expand_abbreviation, vardict)
    start_expr_str = _loop_bound_code(start_expr_node, vardict)
    loopvar = VariableToken(loopvar_node)
    if loopvar in vardict:
        raise TypeError(f"variable {loopvar} already declared")

    register_var(loopvar, "loopvartype", "Scalar", vardict, track_read=False)
    cpp_loopvar = cpp_varops_query.get_cpp_varname(loopvar, vardict)

    code = cpp.indent_code(
        rf"""
    for (int {cpp_loopvar} = {start_expr_str};; {cpp_loopvar}++) {{
    """,
        -4,
    )
    code += cpp.indent_code(init_readflag(loopvar, val=True))
    body_code = generate_code_from_parsetree(repeat_body, vardict)
    # insert conditional break statement
    if in_lookahead(vardict) and not should_proceed(vardict):
        # within the lookahead of an `if`, the records after the counter of
        # the lookahead are not read: the loop ends there, as in
        # EndfParserPy (cycle_repeat_loop) (DLA, IAEA, 29 Nov 2026)
        body_code += cpp.statement("break")
    elif until_lookahead is None:
        logical_expr_str = logical_expr2cppstr(until_cond, vardict)
        body_code += cpp.pureif(
            condition=logical_expr_str,
            code=cpp.statement("break"),
        )
    else:
        body_code += _until_lookahead_code(
            until_cond, until_lookahead, repeat_body, cpp_loopvar, vardict
        )

    code += cpp.indent_code(body_code)
    code += cpp.close_block()
    unregister_var(loopvar, vardict)
    # add code propagated upward from downstream nodes
    code = node.precode + code
    return code



def _until_lookahead_code(until_cond, lookahead_option, repeat_body, cpp_loopvar, vardict):
    """Code of `until <condition> [lookahead=n]` (DLA, IAEA, 29 Nov 2026).

    As for `if ... [lookahead=n]` (generate_code_for_if_statement), the
    body of the loop is executed once more, for the next value of the loop
    variable, with local copies of the variables and the input position
    restored afterwards (reading); when writing, the lookahead evaluates
    the body with the data of the dictionary. The condition is evaluated
    with the loop variable of the current iteration, so that it can refer
    to the variables of the current (`X[k]`) and of the next (`X[k+1]`)
    iteration. The loop ends if the condition is true or if one of its
    variables is not available (no next record of this kind), as in
    EndfParserPy (cycle_repeat_loop).
    """
    if in_lookahead(vardict):
        # within the lookahead of an enclosing `if`: the counter of that
        # lookahead decides; the condition as an ordinary one
        cond_str = _until_condition_str(until_cond, vardict)
        return cpp.pureif(condition=cond_str, code=cpp.statement("break"))
    la_vardict = vardict.copy()
    la_expr = get_child(lookahead_option, "expr")
    la_steps = int(transform_nodes(la_expr.children[0], node2str))
    init_lookahead_counter(la_steps, la_vardict)
    la_body_code = generate_code_from_parsetree(repeat_body, la_vardict)
    cond_str = _until_condition_str(until_cond, la_vardict)
    vardef_code = generate_vardefs(la_vardict, save_state=True)
    remove_lookahead_counter(la_vardict)
    code = cpp.concat(
        [
            cpp.comment("until condition evaluation with lookahead"),
            cpp.statement("bool cpp_until_stop = false"),
            cpp.open_block(),
            cpp.indent_code(get_lookahead_tellg_statement(vardict)),
        ]
    )
    code += cpp.indent_code(
        cpp.block(
            cpp.concat(
                [
                    vardef_code,
                    cpp.statement(f"{cpp_loopvar}++"),
                    cpp.trycatch(
                        la_body_code,
                        get_lookahead_catch_clause(vardict),
                        cpp.comment("// accept failure in lookahead"),
                    ),
                    cpp.statement(f"{cpp_loopvar}--"),
                    cpp.statement(f"cpp_until_stop = {cond_str}"),
                    get_lookahead_seekg_statement(vardict),
                ]
            )
        )
    )
    code += cpp.close_block()
    code += cpp.pureif(condition="cpp_until_stop", code=cpp.statement("break"))
    return code


def _until_condition_str(until_cond, vardict):
    # true if the condition holds or if one of its variables is not
    # available (missing variable ends the loop)
    cond_str = logical_expr2cppstr(until_cond, vardict)
    checks = []
    for node in _iter_if_conditions(until_cond):
        vs = set()
        for child in (node.children[0], node.children[2]):
            vs.update(get_variables_in_expr(child))
        for v in sorted(vs):
            indices = [
                cpp_varops_query.get_idxstr(v, i, vardict)
                for i in range(len(v.indices))
            ]
            checks.append(cpp_varops_query.did_read_var(v, vardict, indices))
    if len(checks) == 0:
        return cond_str
    return "(!(" + cpp.logical_and(checks) + ") || " + cond_str + ")"


def _iter_if_conditions(node):
    if isinstance(node, Tree):
        if node.data == "if_condition":
            yield node
        else:
            for child in node.children:
                yield from _iter_if_conditions(child)

def generate_code_for_stop(node, vardict):
    stop_msg_outer_node = get_child(node, "escaped_stop_message")
    stop_msg_node = get_child(stop_msg_outer_node, "STOP_MESSAGE")
    stop_message = str(stop_msg_node)
    if '"' in stop_message:
        raise ValueError(
            'String in `stop` message must not contain double-quotes (`"`). '
            f"The invalid message: {stop_message}"
        )
    return cpp.throw_runtime_error(
        f"Encountered STOP instruction in recipe: {stop_message}"
    )
