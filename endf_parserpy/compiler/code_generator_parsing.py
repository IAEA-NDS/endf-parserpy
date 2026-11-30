############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2024/05/12
# Last modified:   2026/11/30
# License:         MIT
# Copyright (c) 2024-2026 International Atomic Energy Agency (IAEA)
#
############################################################


from hashlib import md5
from .code_generator_core import generate_vardefs, generate_code_from_parsetree
from . import cpp_boilerplate
from . import cpp_boilerplate_reading
from .code_generator_core import (
    generate_cpp_parse_or_write_fun,
    generate_code_for_varassign,
)
from .code_generator_parsing_core import (
    generate_endf_dict_assignments,
    generate_parse_or_read_verbatim,
    generate_expr_validation,
)
from endf_parserpy.recipe_parser.tree import Token
from .expr_utils.custom_nodes import VariableToken
from .expr_utils.tree_walkers import (
    transform_nodes,
    transform_nodes_inplace,
)
from . import cpp_primitives as cpp
from .cpp_types import cpp_varops_assign
from .cpp_types import cpp_varaux
from . import endf2cpp_aux as aux
from .mode_management import (
    register_numeric_field_getter,
    register_text_field_getter,
    register_tab1_body_getter,
    register_tab2_body_getter,
    register_custom_int_field_getter,
    register_counter_field_getter,
    register_prepare_line_func,
    register_finalize_line_func,
    register_send_line_func,
    register_prepare_line_tape_func,
    register_finalize_line_tape_func,
    register_prepare_section_func,
    register_finalize_section_func,
    register_lookahead_tellg_statement,
    register_lookahead_seekg_statement,
    register_generate_expr_validation_func,
    register_layout_recorder,
    register_record_body_func,
    register_list_bulk_form,
    get_layout_recorder,
    get_list_bulk_recorder,
)
from .endf2cpp_aux import (
    get_numeric_field,
    get_text_field,
    get_tab1_body,
    get_tab2_body,
    get_custom_int_field,
    read_line_la,
    read_raw_line,
)
from .lookahead_management import in_lookahead, ends_at_control_records


def mf_mt_parsefun_name(mf, mt):
    if mt is None or mt == -1:
        return f"parse_mf{mf}"
    return f"parse_mf{mf}mt{mt}"


def _dedup_key(recipe, mf, mt):
    """Hash of everything a generated parse or write function body depends
    on: the recipe text and the MF and MT numbers it is specialized for.

    The generator puts the MF number, and the MT number if it is given
    (``mt`` is None for a recipe that serves all MTs of an MF), into the
    body as constants, whether or not the recipe uses ``MF`` or ``MT`` as
    a variable. A recipe text registered under several MF numbers, or
    under several explicit MT numbers, therefore needs one function per
    (MF, MT), while the same (text, MF, MT) is still shared across
    flavors.
    """
    key = f"{mf}\0{'' if mt is None else mt}\0{recipe}"
    return md5(key.encode()).hexdigest()


def _canonical_parsefun_name(recipe, mf, mt):
    """Stable name derived from the dedup key (:func:`_dedup_key`). The
    same recipe text with the same specialization, in any flavor, gets
    the same canonical name, so the parser function can be emitted once
    into _shared.cpp and reused by every flavor that references it. The
    truncated 16-hex prefix is well below birthday-bound for the few
    hundred functions involved.
    """
    return "parse_recipe_" + _dedup_key(recipe, mf, mt)[:16]


def _mf_mt_dict_varname(mf, mt):
    if mt is None or mt == -1:
        return f"mf{mf}_dict"
    return f"mf{mf}_mt{mt}_dict"


def _get_numeric_field_wrapper(node, idx, dtype, vardict):
    recorder = get_list_bulk_recorder(vardict)
    if recorder is not None and dtype == float:
        # the bulk pass of the body of a LIST record: the value from the
        # decoded body (see ListBulkForm)
        valcode = recorder.field(idx, "parse_opts")
    else:
        valcode = get_numeric_field(idx, dtype, "parse_opts")
    code = ""
    return valcode, code


def _get_text_field_wrapper(node, start, length, vardict, pad=False):
    valcode = get_text_field(start, length)
    code = ""
    return valcode, code


def _get_tab1_body_wrapper(xvar, yvar, nr, np, vardict):
    valcode = get_tab1_body(xvar, yvar, nr, np, "mat", "mf", "mt", "parse_opts")
    code = ""
    return valcode, code


def _get_tab2_body_wrapper(nr, vardict):
    valcode = get_tab2_body(nr, "mat", "mf", "mt", "parse_opts")
    code = ""
    return valcode, code


def _get_custom_int_field_wrapper(node, start, length, vardict, idx=None):
    valcode = get_custom_int_field(start, length)
    code = ""
    return valcode, code


def _get_counter_field_wrapper(node, idx, vardict):
    valcode = get_numeric_field(idx, int, "parse_opts")
    code = ""
    return valcode, code


def _read_send_line_func_wrapper(vardict):
    code = aux.define_current_template("SEND")
    code += aux.read_send("mat", "mf", "parse_opts")
    return code


def _record_body_func_wrapper(template, vardict):
    # error messages for the lines of the body name the record type only
    return aux.define_record_body_template(template)


def _prepare_line_func_wrapper(vardict):
    recorder = get_list_bulk_recorder(vardict)
    if recorder is not None:
        # the bulk pass of the body of a LIST record: the next line of the
        # decoded body (see ListBulkForm)
        return recorder.next_line("cpp_line", "mat", "mf", "mt", "parse_opts")
    code = read_line_la(
        "cpp_line",
        "mat",
        "mf",
        "mt",
        "parse_opts",
        in_lookahead(vardict),
        control=ends_at_control_records(vardict),
    )
    return code


def _finalize_line_func_wrapper(vardict):
    return ""


def _prepare_line_tape_func_wrapper():
    # a view into the input if it is held in memory (see CppLine)
    code = cpp.statement("CppLine cpp_line(parse_opts)")
    return code


def _finalize_line_tape_func_wrapper():
    return ""


def _prepare_section_func_wrapper(sectok, vardict):
    if sectok is None:
        # initialization
        code = cpp.statement("py::dict cpp_parent_dict")
        code += cpp.statement("py::dict cpp_current_dict")
        code += cpp.statement(
            "IndexShifterStore cpp_index_shifter_store(cpp_current_dict, list_mode)"
        )
        return code
    code = aux.open_section(sectok, vardict)
    code += cpp.statement(
        "IndexShifterStore cpp_index_shifter_store(cpp_current_dict, list_mode)"
    )
    return code


def _finalize_section_func_wrapper(sectok, vardict):
    layout_recorder = get_layout_recorder(vardict)
    if layout_recorder is not None:
        layout_recorder.record_section_scope(vardict)
    code = generate_endf_dict_assignments(vardict)
    if sectok is None:
        return code
    code += aux.close_section()
    return code


def _generate_expr_validation_wrapper(actual_value, node, vardict):
    code = generate_expr_validation(actual_value, node, vardict)
    return code


def generate_cpp_parsefun(
    name, endf_recipe, mat=None, mf=None, mt=None, parser=None, layout_recorder=None
):
    """Generate the C++ parse function for an ENDF recipe.

    If a ``layout_recorder`` is given, the result layout determined by
    the code generator is reported to it, see
    :mod:`endf_parserpy.compiler.recipe_layout`. The generated code does
    not depend on this argument.
    """
    vardict = {}
    if layout_recorder is not None:
        register_layout_recorder(layout_recorder, vardict)
    register_numeric_field_getter(_get_numeric_field_wrapper, vardict)
    register_text_field_getter(_get_text_field_wrapper, vardict)
    register_tab1_body_getter(_get_tab1_body_wrapper, vardict)
    register_tab2_body_getter(_get_tab2_body_wrapper, vardict)
    register_custom_int_field_getter(_get_custom_int_field_wrapper, vardict)
    register_counter_field_getter(_get_counter_field_wrapper, vardict)
    register_send_line_func(_read_send_line_func_wrapper, vardict)
    register_prepare_line_func(_prepare_line_func_wrapper, vardict)
    register_finalize_line_func(_finalize_line_func_wrapper, vardict)
    register_prepare_line_tape_func(_prepare_line_tape_func_wrapper, vardict)
    register_finalize_line_tape_func(_finalize_line_tape_func_wrapper, vardict)
    register_prepare_section_func(_prepare_section_func_wrapper, vardict)
    register_finalize_section_func(_finalize_section_func_wrapper, vardict)
    register_generate_expr_validation_func(_generate_expr_validation_wrapper, vardict)
    register_record_body_func(_record_body_func_wrapper, vardict)
    # the bodies of LIST records also in the bulk form (TAB1 bodies: see
    # read_tab1_body)
    register_list_bulk_form(aux.ListBulkForm, vardict)
    register_lookahead_tellg_statement(
        cpp.statement("std::streampos cpp_old_streampos = cont.tellg()"), vardict
    )
    register_lookahead_seekg_statement(
        cpp.statement("cont.seekg(cpp_old_streampos)"), vardict
    )

    var_mat = VariableToken(Token("VARNAME", "MAT"))
    var_mf = VariableToken(Token("VARNAME", "MF"))
    var_mt = VariableToken(Token("VARNAME", "MT"))

    ctrl_code = ""
    ctrl_code += cpp.statement("std::streampos cpp_startpos = cont.tellg()")
    ctrl_code += cpp.statement("CppLine cpp_temp_line(parse_opts)")
    ctrl_code += read_raw_line("cpp_temp_line")
    matval = aux.get_mat_number("cpp_temp_line") if mat is None else str(mat)
    mfval = aux.get_mf_number("cpp_temp_line") if mf is None else str(mf)
    mtval = aux.get_mt_number("cpp_temp_line") if mt is None else str(mt)
    ctrl_code += cpp.statement(f"int mat = {matval}")
    ctrl_code += cpp.statement(f"int mf = {mfval}")
    ctrl_code += cpp.statement(f"int mt = {mtval}")
    ctrl_code += cpp.statement("cont.seekg(cpp_startpos)")

    ctrl_code += generate_code_for_varassign(var_mat, vardict, matval, int)
    ctrl_code += generate_code_for_varassign(var_mf, vardict, mfval, int)
    ctrl_code += generate_code_for_varassign(var_mt, vardict, mtval, int)

    ctrl_code += cpp_varops_assign.store_var_in_endf_dict(var_mat, vardict)
    ctrl_code += cpp_varops_assign.store_var_in_endf_dict(var_mf, vardict)
    ctrl_code += cpp_varops_assign.store_var_in_endf_dict(var_mt, vardict)

    fun_header = cpp_boilerplate_reading.parsefun_header(name)
    fun_footer = cpp_boilerplate_reading.parsefun_footer()
    return generate_cpp_parse_or_write_fun(
        name,
        endf_recipe,
        mat,
        mf,
        mt,
        parser,
        vardict,
        fun_header=fun_header,
        fun_footer=fun_footer,
        fun_setup=ctrl_code,
    )


def generate_master_parsefun(name, recipefuns):
    code = ""
    code += cpp.line("")

    body = ""
    body += cpp.statement("bool is_firstline = true")
    body += cpp.statement("std::streampos curpos")
    # the sections of the material in the order of the input
    body += cpp.statement("py::list mfmt_list")
    # the sections found in the material (see cpp_check_end_records)
    body += cpp.statement("CppSeenSections seen_sections")
    body += cpp.statement("py::dict curdict")
    body += cpp.statement("int mat")
    body += cpp.statement("int mf")
    body += cpp.statement("int mt")
    body += cpp.statement("bool section_encountered = false")
    # the MAT/MF/MT numbers of the last section (see cpp_check_end_records)
    body += cpp.statement("int last_mat = 0")
    body += cpp.statement("int last_mf = 0")
    body += cpp.statement("int last_mt = 0")
    body += cpp.statement("CppLine cpp_line(parse_opts)")
    body += cpp.statement("py::list verbatim_section")
    body += cpp.statement("bool found_tpid = false")
    body += cpp.statement("bool after_fend = false")
    body += cpp.statement("bool after_mend = false")
    body += cpp.statement("bool after_tend = false")
    body += cpp.statement("curpos = cont.tellg()")
    body += cpp.line("while (cpp_getline(cont, cpp_line)) {")
    # no record template in error messages outside the sections
    body += cpp.statement("parse_opts.current_template = nullptr", cpp.INDENT)

    # blank line treatment
    body += cpp.indent_code(
        cpp.pureif(
            aux.is_blank_line(),
            cpp.ifelse(
                cpp.logical_or(["after_tend", "parse_opts.ignore_blank_lines"]),
                # if branch: the next section starts after the blank line
                # (the stream is set back to curpos before it is parsed)
                cpp.statement("curpos = cont.tellg()") + cpp.statement("continue"),
                # else branch
                cpp.throw_runtime_error(
                    "Blank line detected: remove it, or create the parser with "
                    "ignore_blank_lines=True to skip blank lines"
                ),
            ),
        )
    )

    # columns missing from a short line are blanks (see cpp_pad_short_line)
    body += cpp.statement(
        "std::size_t cpp_content_size = cpp_pad_short_line(cpp_line)", cpp.INDENT
    )
    # with accept_non_ascii=false, only printable ASCII characters
    body += cpp.statement(
        "cpp_check_line_ascii(cpp_line, cpp_content_size, cont, parse_opts)",
        cpp.INDENT,
    )
    # (an error for a field that is neither blank nor a number)
    matval = aux.get_mat_number("cpp_line")
    mfval = aux.get_mf_number("cpp_line")
    mtval = aux.get_mt_number("cpp_line")
    body += cpp.statement(f"mat = {matval}", cpp.INDENT)
    body += cpp.statement(f"mf = {mfval}", cpp.INDENT)
    body += cpp.statement(f"mt = {mtval}", cpp.INDENT)
    # The first (non-blank) line is the tape head (TPID) if its MF and MT
    # numbers are 0 and its MAT number (the tape number) is not negative
    # (a line with MAT=-1, MF=0, MT=0 is a TEND record); the tape number
    # and the text are not checked otherwise. As in EndfParserPy and the
    # tape index, any other first line is an error unless the option
    # ignore_missing_tpid is set.
    body += cpp.indent_code(
        cpp.pureif(
            cpp.logical_and(
                [
                    "is_firstline",
                    "parse_opts.ignore_missing_tpid == false",
                    "! (mat >= 0 && mf == 0 && mt == 0)",
                ]
            ),
            cpp.throw_runtime_error("Tape ID (TPID) record missing in first line"),
        )
    )

    conditions = []
    statements = []
    # code preparing the reading of a section: executed before a section
    # is parsed with a recipe function and before a section without a
    # recipe is read verbatim. The stream is set back to the start of the
    # line already read by the loop, which determined the MAT/MF/MT
    # numbers of the section.
    sec_prep_code = cpp.call(
        "cpp_check_end_records",
        "after_fend",
        "after_mend",
        "after_tend",
        "mat",
        "mf",
        "mt",
        "last_mat",
        "last_mf",
        "last_mt",
        "section_encountered",
        "found_tpid",
        "seen_sections",
        "parse_opts",
    )
    sec_prep_code += cpp.statement("after_fend = false")
    sec_prep_code += cpp.statement("section_encountered = true")
    sec_prep_code += cpp.statement("cont.seekg(curpos)")
    sec_prep_code += cpp.pureif("mt != 0", cpp.statement("is_firstline = false"))

    # a SEND record outside a section, if the tape structure is not that
    # of ENDF-6: after a section that the structure has without SEND
    # record, an error of its own (see cpp_check_extra_send)
    conditions.append(
        cpp.logical_and(
            [
                "parse_opts.tape.endf6 == false",
                "parse_opts.ignore_send_records == false",
                "mf != 0",
                "mt == 0",
            ]
        )
    )
    statements.append(
        cpp.statement(
            "cpp_check_extra_send(section_encountered, after_fend, last_mf, "
            "last_mt, parse_opts)"
        )
        + cpp.throw_runtime_error(
            "Invalid line encountered! This line is outside any MF/MT section."
        )
    )
    # with ignore_send_records, a SEND record may also be outside a
    # section (e.g. a second one); it is checked as a SEND record
    conditions.append(
        cpp.logical_and(
            [
                "parse_opts.ignore_send_records",
                "mf != 0",
                "mt == 0",
                "cpp_is_send_record(cpp_line, parse_opts)",
            ]
        )
    )
    statements.append(cpp.line("// skipped"))

    for mf, mfdic in recipefuns.items():
        if isinstance(mfdic, str):
            varname = _mf_mt_dict_varname(mf, None)
            funname = mfdic
            conditions.append(f"mf == {mf}")
            sec_read_code = generate_parse_or_read_verbatim(funname, "parse_opts")
            section_code = sec_prep_code + sec_read_code
            statements.append(section_code)
            continue
        for mt in reversed(sorted(mfdic.keys())):
            funname = mfdic[mt]
            varname = _mf_mt_dict_varname(mf, mt)
            section_code = ""
            if mt == -1:
                curcond = f"mf == {mf}"
            else:
                curcond = f"mf == {mf} && mt == {mt}"
            if mf == 0 and mt == 0:
                # the tape head (see above)
                curcond = cpp.logical_and([curcond, "mat >= 0", "is_firstline"])
                # in case of MF=0/MT=0, we want to register that the tpid record has been read
                section_code += cpp.statement("found_tpid = true")

            sec_read_code = generate_parse_or_read_verbatim(funname, "parse_opts")
            section_code += sec_prep_code + sec_read_code
            statements.append(section_code)
            conditions.append(curcond)

    # if no parser function is registered for an MF/MT section
    # we read it in verbatim
    curcond = cpp.logical_and([f"mf != 0", "mt != 0"])
    # the same preparation as for a section parsed with a recipe: the end
    # record checks, and the stream set back to the first line of the
    # section, which the loop has already read. Without the seekg, the
    # first line of the section was missing from the verbatim lines (a
    # section of one line gave an empty list, which writing rejects).
    curstat = sec_prep_code
    curstat += aux.read_section_verbatim(
        "verbatim_section", "mat", "mf", "mt", "cont", "is_firstline", "parse_opts"
    )
    curstat += cpp.statement("mfmt_list.append(verbatim_section)")
    statements.append(curstat)
    conditions.append(curcond)

    # tend record treatment; with ignore_send_records, the TEND, MEND and
    # FEND records may be anywhere outside the sections
    # (a TEND record also as the first line, which is only possible with
    # ignore_missing_tpid, see above: a section after it is an error, as
    # after any TEND record, and the result is empty without one, as in
    # EndfParserPy)
    position_ok = "parse_opts.ignore_send_records"
    curcond = cpp.logical_and(
        [
            cpp.logical_or(["after_mend == true", "is_firstline", position_ok]),
            aux.is_tend("parse_opts"),
        ]
    )
    curstat = cpp.statement("after_mend = false")
    curstat += cpp.statement("after_tend = true")
    conditions.append(curcond)
    statements.append(curstat)
    # mend record treatment; without the FEND record if the tape
    # structure has none after the sections of the last MF
    curcond = cpp.logical_and(
        [
            cpp.logical_or(
                [
                    "after_fend == true",
                    position_ok,
                    "cpp_mend_without_fend(section_encountered, last_mf, parse_opts)",
                ]
            ),
            aux.is_mend("parse_opts"),
        ]
    )
    curstat = cpp.statement("after_fend = false")
    curstat += cpp.statement("after_mend = true")
    conditions.append(curcond)
    statements.append(curstat)
    # fend record treatment (a MEND or TEND record in a wrong place is not
    # taken as a FEND record; it is an invalid line)
    curcond = cpp.logical_and(
        [
            aux.is_fend("mat", "parse_opts"),
            "mat != 0",
            "mat != -1",
        ]
    )
    curstat = cpp.statement(
        "cpp_check_fend(section_encountered, after_fend, mat, last_mat, last_mf, "
        "parse_opts)"
    )
    curstat += cpp.statement("after_fend = true")
    conditions.append(curcond)
    statements.append(curstat)

    # default branch (the line is added by cpp_rethrow_parse_error)
    default_code = cpp.throw_runtime_error(
        "Invalid line encountered! This line is outside any MF/MT section."
    )

    body += cpp.indent_code(
        cpp.conditional_branches(conditions, statements, default=default_code)
    )
    body += cpp.statement("curpos = cont.tellg()", cpp.INDENT)
    body += cpp.statement("is_firstline = false", cpp.INDENT)
    body += cpp.close_block()
    # Mirror the Python parser's post-loop SEND/FEND/MEND/TEND completeness
    # check: in strict mode the file must end with a TEND record. Without
    # this, a tape truncated mid-section silently parses on the C++ side
    # (issue #57).
    eof_check = cpp.pureif(
        "after_mend == true",
        cpp.throw_runtime_error(
            "Reached End-Of-File but Tape End (TEND) record missing"
        ),
    )
    eof_check += cpp.pureif(
        "after_fend == true && after_mend == false",
        cpp.throw_runtime_error(
            "Reached End-Of-File but Material End (MEND) "
            "and Tape End (TEND) records missing"
        ),
    )
    eof_check += cpp.pureif(
        "after_fend == false && after_mend == false && after_tend == false "
        "&& section_encountered == true",
        cpp.throw_runtime_error(
            "Reached End-Of-File while still in an open MF/MT section; "
            "Section End records are missing"
        ),
    )
    body += cpp.pureif(
        "parse_opts.ignore_send_records == false && after_tend == false",
        eof_check,
    )
    body += cpp.statement("return mfmt_list")

    args = (
        ("std::istream&", "cont"),
        ("py::object", "exclude"),
        ("py::object", "include"),
        # the template of the record being read is stored in the parsing
        # options of the caller (see cpp_rethrow_parse_error)
        ("ParsingOptions&", "parse_opts"),
    )
    code += cpp.function(name, body, "py::list", *args)
    code += cpp.line("")
    return code


def _split_wrapper_names(entry):
    """Accept either a single name string (legacy) or a (outer, inner_istream)
    pair. Returns ``(outer_name, inner_callee_name)`` where the wrapper is
    named ``outer_name`` and its body calls ``inner_callee_name + '_istream'``.
    """
    if isinstance(entry, (tuple, list)):
        return entry[0], entry[1]
    return entry, entry


def _tolerated_log_setup(stream):
    """The log of the tolerated mismatches of a call (see
    cpp_report_tolerated), used if the argument ``tolerated`` is a list."""
    code = cpp.statement("cpp_tolerated_log cpp_tolerated")
    code += cpp.statement(f"cpp_tolerated.stream = &{stream}")
    code += cpp.pureif(
        "! tolerated.is_none()",
        cpp.statement("parse_opts.tolerated = &cpp_tolerated"),
    )
    return code


def _return_parsed(callcode, stream, report_tolerated=False):
    """Return the result of a parse function; an error message gets the
    template of the record and the line being read and is escaped (see
    cpp_rethrow_parse_error). With ``report_tolerated``, the mismatches
    tolerated (see :func:`_tolerated_log_setup`) are appended to the list
    ``tolerated`` after a successful parse."""
    code = cpp.line("try {")
    if report_tolerated:
        code += cpp.statement(f"py::list cpp_result = {callcode}", cpp.INDENT)
        code += cpp.statement(
            f"cpp_report_tolerated(cpp_tolerated, {stream}, tolerated)", cpp.INDENT
        )
        code += cpp.statement("return cpp_result", cpp.INDENT)
    else:
        code += cpp.statement(f"return {callcode}", cpp.INDENT)
    code += cpp.line("} catch (const py::error_already_set&) {")
    code += cpp.statement("throw", cpp.INDENT)
    code += cpp.line("} catch (const std::runtime_error& cpp_exc) {")
    code += cpp.statement(
        f"cpp_rethrow_parse_error(cpp_exc, {stream}, parse_opts)", cpp.INDENT
    )
    code += cpp.close_block()
    return code


def _default_tape_code():
    """Set the tape structure of the flavor if the options give none (see
    :func:`tape_structure_code`)."""
    return cpp.statement("cpp_flavor_tape_rules(parse_opts)")


def tape_structure_code(tape_structure, opts_type):
    """The function ``cpp_flavor_tape_rules`` that sets the tape structure
    of a flavor in options of the type ``opts_type`` that give none, or
    the empty string for the structure of ENDF-6, the default of the
    options."""
    if tape_structure is None or tape_structure.is_endf6:
        return ""
    flags, sections, mf_asc, blank, default = tape_structure.cpp_options()
    code = cpp.line(f"inline void cpp_flavor_tape_rules({opts_type}& opts) {{")
    code += cpp.statement("if (opts.tape_given) return", cpp.INDENT)
    code += cpp.statement(
        "static const unsigned char mf_flags[100] = {"
        + ", ".join(str(f) for f in flags)
        + "}",
        cpp.INDENT,
    )
    code += cpp.statement("TapeRules& t = opts.tape", cpp.INDENT)
    code += cpp.statement(
        "for (int i = 0; i < 100; i++) t.mf_flags[i] = mf_flags[i]", cpp.INDENT
    )
    code += cpp.statement("t.sections.clear()", cpp.INDENT)
    for key, value in sections:
        code += cpp.statement(
            f"t.sections.push_back(std::make_pair({key}, (unsigned char) {value}))",
            cpp.INDENT,
        )
    code += cpp.statement(f"t.default_flags = {default}", cpp.INDENT)
    code += cpp.statement(f"t.mf_asc = {'true' if mf_asc else 'false'}", cpp.INDENT)
    code += cpp.statement(f"t.blank_fill = {'true' if blank else 'false'}", cpp.INDENT)
    code += cpp.statement("t.endf6 = false", cpp.INDENT)
    check_repeat = (not all(f & 8 for f in flags) or not mf_asc) and (
        any(not f & 4 for f in flags) or any(not v & 4 for _, v in sections)
    )
    code += cpp.statement(
        f"t.check_repeat = {'true' if check_repeat else 'false'}", cpp.INDENT
    )
    code += cpp.close_block()
    code += cpp.line("")
    return code


def generate_cpp_parsefun_wrappers_string(
    parsefuns, *extra_args, report_tolerated=False, default_tape=False
):
    # the parsing options (set below) must be among the arguments;
    # report_tolerated: the function has the last argument `tolerated`, a
    # list to which the tolerated mismatches are appended (or None)
    assert any(arg[1] == "parse_opts" for arg in extra_args)
    args_str = ", ".join(arg[0] + " " + arg[1] for arg in extra_args)
    args_str2 = ", ".join(arg[1] for arg in extra_args)
    args_str2 = ", " + args_str2 if args_str2 != "" else args_str2
    if report_tolerated:
        args_str += ", py::object tolerated"
    args_str = ", " + args_str if args_str != "" else args_str
    code = ""
    for entry in parsefuns:
        outer, inner = _split_wrapper_names(entry)
        # the data is a Python string (each character is mapped to the
        # byte with the same code) or bytes, which are parsed in place
        code += cpp.line(f"py::list {outer}(py::object strcont{args_str}) {{")
        code += cpp.statement("cpp_gc_pause cpp_gc_guard", cpp.INDENT)
        if default_tape:
            code += cpp.indent_code(_default_tape_code(), cpp.INDENT)
        code += cpp.statement("const char* cpp_data", cpp.INDENT)
        code += cpp.statement("std::size_t cpp_size", cpp.INDENT)
        code += cpp.statement("py::object cpp_data_holder", cpp.INDENT)
        code += cpp.statement(
            "cpp_parse_input_bytes(strcont, cpp_data, cpp_size, cpp_data_holder)",
            cpp.INDENT,
        )
        code += cpp.statement(
            "cpp_memory_streambuf cpp_membuf(cpp_data, cpp_size)",
            cpp.INDENT,
        )
        code += cpp.statement("std::istream cpp_instream(&cpp_membuf)", cpp.INDENT)
        # lines are read as views into the data (see CppLine)
        code += cpp.statement("parse_opts.memory_input = &cpp_membuf", cpp.INDENT)
        if report_tolerated:
            code += cpp.indent_code(_tolerated_log_setup("cpp_instream"), cpp.INDENT)
        code += cpp.indent_code(
            _return_parsed(
                f"{inner}_istream(cpp_instream{args_str2})",
                "cpp_instream",
                report_tolerated,
            ),
            cpp.INDENT,
        )
        code += cpp.close_block()
        code += cpp.line("")
    return code


def generate_cpp_parsefun_wrappers_file(
    parsefuns, *extra_args, report_tolerated=False, default_tape=False
):
    # the parsing options (read below) must be among the arguments; for
    # report_tolerated, see generate_cpp_parsefun_wrappers_string
    assert any(arg[1] == "parse_opts" for arg in extra_args)
    args_str = ", ".join(arg[0] + " " + arg[1] for arg in extra_args)
    args_str2 = ", ".join(arg[1] for arg in extra_args)
    args_str2 = ", " + args_str2 if args_str2 != "" else args_str2
    if report_tolerated:
        args_str += ", py::object tolerated"
    args_str = ", " + args_str if args_str != "" else args_str
    code = ""
    for entry in parsefuns:
        outer, inner = _split_wrapper_names(entry)
        code += cpp.line(f"py::list {outer}_file(std::string& filename{args_str}) {{")
        code += cpp.statement("cpp_gc_pause cpp_gc_guard", cpp.INDENT)
        if default_tape:
            code += cpp.indent_code(_default_tape_code(), cpp.INDENT)
        # by default, the whole file is read into memory, which makes
        # repositioning in the stream (at section starts and in lookaheads)
        # cheap; with load_file_into_memory=false, the file is read through
        # the file stream, which needs less memory
        stream_code = cpp.statement("parse_opts.memory_input = nullptr")
        stream_code += cpp.statement(
            "std::ifstream inpfile(filename, std::ios::binary)"
        )
        stream_code += cpp.pureif(
            cpp.logical_not("inpfile.is_open()"),
            cpp.statement(
                "throw std::ifstream::failure" + '("failed to open file " + filename)'
            ),
        )
        if report_tolerated:
            stream_code += _tolerated_log_setup("inpfile")
        stream_code += _return_parsed(
            f"{inner}_istream(inpfile{args_str2})", "inpfile", report_tolerated
        )
        code += cpp.indent_code(
            cpp.pureif(
                cpp.logical_not("parse_opts.load_file_into_memory"), stream_code
            ),
            cpp.INDENT,
        )
        code += cpp.statement("cpp_file_content cpp_content(filename)", cpp.INDENT)
        code += cpp.statement(
            "cpp_memory_streambuf cpp_membuf(cpp_content.data(), cpp_content.size())",
            cpp.INDENT,
        )
        code += cpp.statement("std::istream cpp_instream(&cpp_membuf)", cpp.INDENT)
        # lines are read as views into the data (see CppLine)
        code += cpp.statement("parse_opts.memory_input = &cpp_membuf", cpp.INDENT)
        if report_tolerated:
            code += cpp.indent_code(_tolerated_log_setup("cpp_instream"), cpp.INDENT)
        code += cpp.indent_code(
            _return_parsed(
                f"{inner}_istream(cpp_instream{args_str2})",
                "cpp_instream",
                report_tolerated,
            ),
            cpp.INDENT,
        )
        code += cpp.close_block()
        code += cpp.line("")
    return code


def _parsefun_forward_decl(istream_name):
    return cpp.line(
        f"py::dict {istream_name}(std::istream& cont, ParsingOptions& parse_opts);"
    )


def generate_all_cpp_parsefuns_code(
    recipes, module_name, shared_registry=None, forward_decls=None, tape_structure=None
):
    """Generate all per-(mf, mt) parse functions plus wrappers, master
    dispatcher, and pybind glue for one ENDF flavor.

    When ``shared_registry`` is provided (dict with keys ``"parse"`` and
    ``"write"``), per-recipe parse function bodies are deduplicated across
    flavors via canonical names derived from the recipe text and the
    MF/MT the body is specialized for (:func:`_dedup_key`). The full body
    is stored in the registry only the first time a given key is
    encountered; subsequent encounters (whether in the same flavor or in a
    later flavor) just emit a forward declaration in the per-flavor code
    so the dispatcher and wrappers can link to the canonical symbol that
    will be compiled once into ``_shared.cpp``.
    """
    dedup = shared_registry is not None
    parsefuns_code = ""
    recipefuns = {}
    forward_decls_seen = set()
    if dedup:
        parse_reg = shared_registry.setdefault("parse", {})

    def _route(recipe, outer_name, mf, mt_):
        nonlocal parsefuns_code
        if not dedup:
            parsefuns_code += generate_cpp_parsefun(
                outer_name + "_istream", recipe, mf=mf, mt=mt_
            )
            return outer_name
        recipe_hash = _dedup_key(recipe, mf, mt_)
        canonical = _canonical_parsefun_name(recipe, mf, mt_)
        canonical_istream = canonical + "_istream"
        if recipe_hash not in parse_reg:
            parse_reg[recipe_hash] = (
                canonical,
                generate_cpp_parsefun(canonical_istream, recipe, mf=mf, mt=mt_),
            )
        if canonical_istream not in forward_decls_seen:
            # the declarations go into the list `forward_decls` if given,
            # e.g. to place them outside of the namespace of the flavor
            if forward_decls is None:
                parsefuns_code += _parsefun_forward_decl(canonical_istream)
            else:
                forward_decls.append(_parsefun_forward_decl(canonical_istream))
            forward_decls_seen.add(canonical_istream)
        return canonical

    for mf, mt_recipes in recipes.items():
        if isinstance(mt_recipes, str):
            print(f"MF: {mf}")
            outer_name = mf_mt_parsefun_name(mf, None)
            inner_name = _route(mt_recipes, outer_name, mf=mf, mt_=None)
            recipefuns[mf] = inner_name
            continue
        for mt, recipe in mt_recipes.items():
            print(f"MF: {mf} MT: {mt}")
            outer_name = mf_mt_parsefun_name(mf, mt)
            mt_ = mt if mt != -1 else None
            inner_name = _route(recipe, outer_name, mf=mf, mt_=mt_)
            curdic = recipefuns.setdefault(mf, {})
            curdic[mt] = inner_name

    # the master function calling the per-(mf, mt) parse functions; only
    # it is called from Python (via the wrappers below), so no wrappers
    # are generated for the parse functions of the single sections
    master_parsefun_code = generate_master_parsefun("parse_endf_istream", recipefuns)
    # the tape structure of the flavor if it is not that of ENDF-6, the
    # default of the options
    tape_code = tape_structure_code(tape_structure, "ParsingOptions")
    default_tape = tape_code != ""
    # the mismatches tolerated are appended to the list given as the
    # argument `tolerated` (see cpp_report_tolerated)
    parsefun_wrappers_code1 = generate_cpp_parsefun_wrappers_string(
        ["parse_endf"],
        ("py::object", "exclude"),
        ("py::object", "include"),
        ("ParsingOptions", "parse_opts"),
        report_tolerated=True,
        default_tape=default_tape,
    )
    parsefun_wrappers_code2 = generate_cpp_parsefun_wrappers_file(
        ["parse_endf"],
        ("py::object", "exclude"),
        ("py::object", "include"),
        ("ParsingOptions", "parse_opts"),
        report_tolerated=True,
        default_tape=default_tape,
    )
    pybind_glue = ""
    pybind_glue += cpp_boilerplate.register_cpp_parsefuns(
        ["parse_endf"],
        'py::arg("cont")',
        'py::arg("exclude") = py::none()',
        'py::arg("include") = py::none()',
        'py::arg("parse_opts") = default_parsing_options()',
        'py::arg("tolerated") = py::none()',
    )
    pybind_glue += cpp_boilerplate.register_cpp_parsefuns(
        ["parse_endf_file"],
        'py::arg("filename")',
        'py::arg("exclude") = py::none()',
        'py::arg("include") = py::none()',
        'py::arg("parse_opts") = default_parsing_options()',
        'py::arg("tolerated") = py::none()',
    )

    all_parsefun_codes = (
        parsefuns_code
        + tape_code
        + master_parsefun_code
        + parsefun_wrappers_code1
        + parsefun_wrappers_code2
    )
    return all_parsefun_codes, pybind_glue
