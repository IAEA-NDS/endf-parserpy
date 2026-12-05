############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2024/05/15
# Last modified:   2026/12/05
# License:         MIT
# Copyright (c) 2024-2026 International Atomic Energy Agency (IAEA)
#
############################################################

from endf_parserpy.recipe_parser.tree import Tree
from endf_parserpy.recipe_parser.tree import Token
from endf_parserpy.utils.tree_utils import get_child, get_name
from .expr_utils.equation_utils import get_variables_in_expr
from .expr_utils.custom_nodes import VariableToken
from .expr_utils.tree_walkers import transform_nodes
from .expr_utils.node_trafos import node2cppstr, CppFloatValue
from .expr_utils.conversion import convert_to_exprtree
from .node_checks import (
    is_extvar,
    is_loop,
    is_section,
    is_list,
    is_abbreviation,
)
from .lookahead_management import in_lookahead
from . import endf2cpp_aux as aux
from .endf2cpp_aux_writing import write_section_verbatim
from .cpp_types import cpp_varaux
from .cpp_types.cpp_varops_query import (
    get_idxstr,
    expr2str_shiftidx,
    condition_variable_key,
    condition_variables,
)
from .cpp_types.cpp_type_information import get_query_modules
from .cpp_types.cpp_vartype_handling import has_loopvartype
from .expr_utils.exceptions import VariableMissingError
from .cpp_types.cpp_dtype_aux import map_dtype
from .cpp_types.cpp_varaux import get_cpp_varname
from . import cpp_primitives as cpp
from .variable_management import (
    expand_abbreviation,
    get_var_types,
    find_parent_dict,
)


def _own_dtype(node, vardict, dtype):
    # In arithmetic, a variable enters with its own type (as when
    # reading), e.g. an integer variable in an expression for a float
    # field remains an integer, so that the arithmetic is exact.
    vartypes = get_var_types(node, vardict)
    if vartypes is None:
        return dtype
    dtypes = set(v[0] for v in vartypes)
    if dtypes == {int} or dtypes == {float}:
        return dtypes.pop()
    return dtype


def _count_name(node, name, abbrevs, depth=0):
    # occurrences of a variable name in node (with any number of indices),
    # also in the indices of variables and in the expressions of the
    # abbreviations used in node
    if isinstance(node, Token):
        count = 0
        if node.type in ("VARNAME", "VARIABLE"):
            count += 1 if str(node) == name else 0
            if str(node) in abbrevs and depth < 20:
                count += _count_name(abbrevs[str(node)], name, abbrevs, depth + 1)
        for idx in getattr(node, "indices", ()):
            count += _count_name(idx, name, abbrevs, depth)
        return count
    return sum(_count_name(c, name, abbrevs, depth) for c in node.children)


def _abbreviations(node, abbrevs):
    # the abbreviations defined in node added to abbrevs (by name)
    if isinstance(node, Token):
        return
    if is_abbreviation(node):
        abbrevs[str(get_child(node, "VARNAME"))] = get_child(node, "expr")
    for c in node.children:
        _abbreviations(c, abbrevs)


def _contains_lookahead(node):
    if isinstance(node, Token):
        return False
    if node.data == "lookahead_option":
        return True
    return any(_contains_lookahead(c) for c in node.children)


def _loops_of_scope(node):
    # The loops around node (not node itself) from the innermost one
    # outwards, within the scope of node, i.e. with the same
    # IndexShifterStore, up to the first loop that contains a lookahead,
    # whose records are generated twice (excluded).
    curnode = node
    while getattr(curnode, "parent", None) is not None:
        parent = curnode.parent
        # sections and the bodies of named LIST records have their own
        # IndexShifterStore
        if is_section(parent):
            return
        if is_list(parent) and get_name(curnode) == "list_body":
            if get_child(parent, "list_name", nofail=True) is not None:
                return
        if is_loop(parent):
            if _contains_lookahead(parent):
                return
            yield parent
        curnode = parent


def _hoisting_loop(vartok, site, vardict):
    # The outermost loop around the field `site` (in the same scope) in
    # which the variable occurs only in this field (as any variable with
    # this name, in any expression, condition, loop bound, index or
    # abbreviation), or None. The loop must not contain a lookahead, whose
    # records are generated twice.
    name = str(vartok)
    abbrevs = {str(k): v for k, v in vardict.get("__abbrevs", {}).items()}
    loop = None
    for parent in _loops_of_scope(site):
        _abbreviations(parent, abbrevs)
        if _count_name(parent, name, abbrevs) != 1:
            break
        loop = parent
    return loop


def _function_registry(vardict, name):
    # a registry of a generated function, shared by all its scopes (stored
    # with its basic operations)
    curdict = vardict
    while "__basic_ops" not in curdict:
        if "__up" not in curdict:
            return None
        curdict = curdict["__up"]
    return curdict["__basic_ops"].setdefault(name, {})


def _accessor_registry(vardict):
    # accessors of a generated function by loop and variable name
    return _function_registry(vardict, "array_accessors")


def get_array_accessor(vartok, site, vardict):
    """Name of a CppArrayAccessor of an array variable in a loop.

    If the value of an indexed variable in the field ``site`` of a record
    in a loop is retrieved from the dictionary, and the variable occurs
    nowhere else in the loop, an accessor of the variable is declared
    before the outermost such loop (see :func:`_hoisting_loop`), whose
    ``get`` retrieves an element with less overhead than ``get_value``
    with the same result. The accessor does nothing before its first use,
    so that a loop without iterations is not affected. ``None`` if this
    is not applicable.
    """
    if site is None or len(vartok.indices) == 0 or in_lookahead(vardict):
        return None
    registry = _accessor_registry(vardict)
    if registry is None:
        return None
    loop = _hoisting_loop(vartok, site, vardict)
    if loop is None:
        return None
    key = (id(loop), str(vartok))
    if key not in registry:
        accname = f"cpp_wacc_{len(registry) + 1}"
        registry[key] = accname
        loop.append_precode(
            cpp.statement(
                f"CppArrayAccessor<{len(vartok.indices)}> {accname}"
                + f'(cpp_index_shifter_store, "{vartok}")'
            )
        )
    return registry[key]


def _record_retrieval(vartok, idxstrs, site, vardict):
    # The element of an array variable with the index expressions idxstrs
    # is retrieved from the dictionary for the value of the field `site`
    # (see retrieves_element)
    registry = _function_registry(vardict, "retrieved_elements")
    if registry is None:
        return
    registry.setdefault(id(site), set()).add((str(vartok), tuple(idxstrs)))


def retrieves_element(vartok, indices, site, vardict):
    """Whether the value of the field ``site`` is retrieved with an element
    of the variable whose leading index expressions are ``indices``.

    The value of a field of a record (outside a lookahead) is retrieved
    from the dictionary before the code assigning it to the variables in
    the field is executed, and without a default value, i.e. it either
    raises an exception or has accessed every level of the variable with
    the indices of the element (with ``CppArrayAccessor::get`` or
    ``IndexShifterStore::get_value``). Afterwards, registering an element
    whose indices are leading indices of this element with the index
    bookkeeping (``register_element``) changes nothing: the start index of
    each of these levels is already set, and the positions relative to
    them are valid.
    """
    if site is None or vardict is None or in_lookahead(vardict):
        return False
    registry = _function_registry(vardict, "retrieved_elements")
    if registry is None:
        return False
    num = len(indices)
    return any(
        name == str(vartok) and len(idxstrs) >= num and idxstrs[:num] == tuple(indices)
        for name, idxstrs in registry.get(id(site), ())
    )


def get_element_registrar(vartok, placement, vardict):
    """Name of a CppElementRegistrar of an array variable in a loop.

    If code registering elements of a nested array with the index
    bookkeeping (``register_element``) is placed at the node
    ``placement`` (in the code of a field or before a loop) inside a loop
    of the same scope, a registrar of the variable is declared before the
    outermost such loop (see :func:`_loops_of_scope`), which looks up the
    index bookkeeping of the variable in the IndexShifterStore once
    instead of at each registration, with the same result. The registrar
    does nothing before its first use. ``None`` if this is not applicable.
    """
    if placement is None or vardict is None or in_lookahead(vardict):
        return None
    registry = _function_registry(vardict, "element_registrars")
    if registry is None:
        return None
    loop = None
    for loop in _loops_of_scope(placement):
        pass
    if loop is None:
        return None
    key = (id(loop), str(vartok))
    if key not in registry:
        regname = f"cpp_wreg_{len(registry) + 1}"
        registry[key] = regname
        loop.append_precode(
            cpp.statement(
                f'CppElementRegistrar {regname}(cpp_index_shifter_store, "{vartok}")'
            )
        )
    return registry[key]


def get_node_value_using_endf_dict(
    node,
    index_shifter_store,
    dtype,
    vardict,
    defaults=None,
    idx=None,
    in_arithmetic=False,
    site=None,
):
    defaults = {} if defaults is None else defaults
    if not isinstance(node, VariableToken):
        return node2cppstr(node)
    if in_arithmetic and dtype in (int, float):
        dtype = _own_dtype(node, vardict, dtype)

    # if variable is of loopvartype, we do not read it
    # from the Python dictionary but directly from the cpp variable
    vartypes = get_var_types(node, vardict)
    if vartypes is not None and any(v[0] == "loopvartype" for v in vartypes):
        assert len(vartypes) == 1
        return get_cpp_varname(node, vardict, dtype=vartypes[0][0])

    varname = str(node)
    idxstrs = []
    for i, idxtok in enumerate(node.indices):
        curidxstr = get_idxstr(node, i, vardict)
        idxstrs.append(curidxstr)

    if site is not None and len(idxstrs) > 0 and dtype not in defaults:
        if not in_lookahead(vardict):
            _record_retrieval(node, idxstrs, site, vardict)

    if dtype in (int, float) and dtype not in defaults and idx is None:
        accname = get_array_accessor(node, site, vardict)
        if accname is not None:
            idcs = ", ".join(idxstrs)
            valcode = f"{accname}.get<{map_dtype(dtype)}>({{{idcs}}})"
            return CppFloatValue(valcode) if dtype == float else valcode

    idcsarg = "std::vector<int>({" + ", ".join(idxstrs) + "})"
    defval = "py::none()" if dtype not in defaults else f"py::cast({defaults[dtype]})"
    retobj = f'{index_shifter_store}.get_value("{varname}", {idcsarg}, {defval})'

    # if the accessed object is a container
    # the idx specification allows to get a specific
    # element of this container rather than the entire container.
    if idx is not None:
        retobj += f"[py::cast({idx})]"
    if dtype is None:
        return retobj
    return _cast_pyobj(retobj, dtype, varname)


def _cast_pyobj(retobj, dtype, varname):
    # the C++ value of type dtype of the Python object retobj (code) of
    # the variable varname
    dtypestr = map_dtype(dtype)
    if dtype == "intvec":
        # tables of TAB1/TAB2 records, fast path for numpy arrays; the
        # error of an element that is not an integer names the variable
        valcode = f'cpp_cast_int_vector({retobj}, "{varname}")'
    elif dtype == "floatvec":
        # tables of TAB1/TAB2 records, fast path for numpy arrays
        valcode = f"cpp_cast_vector<{dtypestr}>({retobj})"
    elif dtype == int:
        # a float with an integral value is accepted as in EndfParserPy,
        # another value raises an error naming the variable
        valcode = f'cpp_cast_int({retobj}, "{varname}")'
    elif dtype == str:
        # text: each character becomes the byte with the same code
        valcode = f'cpp_text_from_pyobj({retobj}, "{varname}")'
    else:
        valcode = f"py::cast<{dtypestr}>({retobj})"
    # values of float fields enter arithmetic as doubles, see `cpp_operand`
    return CppFloatValue(valcode) if dtype == float else valcode


def _index_code(node, vardict, values):
    # an index of a variable of a condition, with the values of the
    # variables in it taken from the dictionary (see
    # condition_values_from_dictionary)
    if isinstance(node, VariableToken):
        key = condition_variable_key(node)
        if key in values:
            return values[key][0]
    return expr2str_shiftidx(node, vardict)


def condition_values_from_dictionary(variables, vardict):
    """The values of the variables of the condition of a lookahead
    statement, for its evaluation with the dictionary when writing, as in
    EndfParserPy (see ``register_condition_from_dictionary``).

    The value of a variable (or of an element of an array) is that of
    its C++ variable if it has been assigned, e.g. read before the
    statement, and otherwise that in the dictionary of the section, with
    the conversion of a field of its type (an integer variable accepts a
    float with an integral value). A variable missing from the dictionary
    is not available. The variables in an index (in ``variables`` before
    the variable, see ``condition_variables``) are taken in the same way;
    an element with an index variable that is not available is not
    available either. A loop variable keeps its C++ variable.

    Returns the code, to be placed in a block of its own before the
    evaluation of the condition, and a dict with the C++ expressions of
    the value and of the availability for the key of each variable
    (``condition_variable_key``).
    """
    code = ""
    values = {}
    for vartok in variables:
        if has_loopvartype(vartok, vardict):
            continue
        if find_parent_dict(vartok, vardict) is None:
            raise VariableMissingError(f"variable {vartok} missing/not encountered")
        vartypes = get_var_types(vartok, vardict)
        if len(vartypes) != 1:
            raise TypeError(f"variable {vartok} of the condition has several types")
        dtype, specialtype = vartypes[0]
        query = next(
            q for q in get_query_modules() if q.is_responsible(vartok, vardict)
        )
        idxstrs = [
            transform_nodes(idx, _index_code, vardict, values) for idx in vartok.indices
        ]
        # the index variables taken from the dictionary must be available
        guards = [
            values[condition_variable_key(w)][1]
            for idx in vartok.indices
            for w in condition_variables(idx, with_indices=False)
            if condition_variable_key(w) in values
        ]
        num = len(values) + 1
        value = f"cpp_cond_val_{num}"
        avail = f"cpp_cond_avail_{num}"
        cppvar = query.assemble_extvarname(
            query.get_cpp_varname(vartok, vardict), idxstrs
        )
        idcs = "{" + ", ".join(idxstrs) + "}"
        lookup = cpp.concat(
            [
                cpp.statement("py::object cpp_cond_obj"),
                cpp.statement(
                    f'{avail} = cpp_index_shifter_store.find_value("{vartok}", '
                    + f"{idcs}, cpp_cond_obj)"
                ),
                cpp.pureif(
                    avail,
                    cpp.statement(
                        f"{value} = " + _cast_pyobj("cpp_cond_obj", dtype, str(vartok))
                    ),
                ),
            ]
        )
        read_check = query.did_read_var(vartok, vardict, idxstrs)
        evaluation = cpp.ifelse(avail, cpp.statement(f"{value} = {cppvar}"), lookup)
        code += cpp.comment(f"the value of {condition_variable_key(vartok)}")
        code += cpp.statement(f"{map_dtype(dtype)} {value}{{}}")
        if guards:
            code += cpp.statement(f"bool {avail} = false")
            evaluation = cpp.statement(f"{avail} = {read_check}") + evaluation
            code += cpp.pureif(cpp.logical_and(guards), evaluation)
        else:
            code += cpp.statement(f"bool {avail} = {read_check}")
            code += evaluation
        values[condition_variable_key(vartok)] = (
            CppFloatValue(value) if dtype == float else value,
            avail,
        )
    return code, values


def get_expr_value_using_endf_dict(
    node, index_shifter_store, dtype, vardict, defaults=None, idx=None, site=None
):
    node = convert_to_exprtree(node)
    node = transform_nodes(node, expand_abbreviation, vardict)
    valcode = transform_nodes(
        node,
        get_node_value_using_endf_dict,
        index_shifter_store,
        dtype,
        vardict,
        defaults,
        idx=idx,
        in_arithmetic=contains_arithmetic(node),
        site=site,
    )
    return valcode


def contains_arithmetic(node):
    """Whether the (converted) expression tree contains an operation."""
    return isinstance(node, Tree)


def get_mat_from_mfmt_section(mfmt_dict):
    code = f"get_mat_from_mfmt_section({mfmt_dict}, mf, mt)"
    return code


def generate_section_writing_code(funname, write_opts):
    # the section mt_dict (the MF and MT numbers of a parsed section are
    # set, see cpp_material_sections)
    code = cpp.ifelse(
        "py::isinstance<py::dict>(mt_dict)",
        # call the mf/mt section specific write function
        cpp.statement(
            f"{funname}_ostream(cont, py::cast<py::dict>(mt_dict), {write_opts})"
        ),
        write_section_verbatim("cont", "py::cast<py::list>(mt_dict)", "write_opts"),
    )
    return code
