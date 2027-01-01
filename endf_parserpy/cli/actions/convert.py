############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2025/03/24
# Last modified:   2027/01/01
# License:         MIT
# Copyright (c) 2025-2026 International Atomic Energy Agency (IAEA)
#
############################################################

import sys
import json
from pathlib import Path
from ..cmd_utils import (
    add_common_cmd_parser_args,
    fail_on_parse_error,
    get_endf_parser,
    located_parse_error,
    open_endf_file,
)
from endf_parserpy import (
    EndfPath,
    iter_parse_tape_file,
    parse_tape_file,
    write_tape_file,
)
from endf_parserpy.utils.user_tools import _labelled_sections, sanitize_fieldname_types


COMMAND_NAME = "convert"


def add_subparser(subparsers):
    parser_convert = subparsers.add_parser(COMMAND_NAME)
    add_common_cmd_parser_args(parser_convert)
    formats = ["endf", "json"]
    parser_convert.add_argument(
        "sourcefile", type=str, help="file that should be converted"
    )
    parser_convert.add_argument(
        "destfile", type=str, help="new file with the desired format"
    )
    parser_convert.add_argument(
        "--indent", type=int, nargs="?", help="Indent used for JSON output formatting"
    )
    parser_convert.add_argument(
        "--to", type=str, choices=formats, required=True, help="Destination file format"
    )
    parser_convert.add_argument(
        "--explain",
        action="store_true",
        help="Augment JSON output with <varname>-description fields",
    )


def perform_action(args):
    assert args["subcommand"] == COMMAND_NAME
    explain = args["explain"]
    dest_format = args["to"]
    if explain and dest_format != "json":
        print(
            f"{COMMAND_NAME}: --explain can only be used with --to json",
            file=sys.stderr,
        )
        sys.exit(1)
    parser = get_endf_parser(args, allow_cpp=not explain)
    sourcefile = Path(args["sourcefile"])
    destfile = Path(args["destfile"])
    json_dump_kwargs = {
        "indent": args["indent"],
    }
    if not sourcefile.is_file():
        print(f"File {sourcefile} does not exist")
        sys.exit(1)
    if destfile.is_file():
        print(f"The destination file {destfile} already exists. Aborting.")
        sys.exit(1)
    if dest_format == "endf":
        retcode = _convert_to_endf(parser, sourcefile, destfile)
    elif dest_format == "json":
        retcode = _convert_to_json(
            parser, sourcefile, destfile, json_dump_kwargs, explain=explain
        )
    sys.exit(retcode)


def _attach_descriptions_to_list(lst, parser, prefix):
    for idx, elem in enumerate(lst):
        if isinstance(elem, dict):
            _attach_descriptions_to_dict(elem, parser, prefix + (idx,))
        elif isinstance(elem, list):
            _attach_descriptions_to_list(elem, parser, prefix + (idx,))


def _attach_descriptions_to_dict(dic, parser, prefix):
    items = list(dic.items())
    dic.clear()
    for key, value in items:
        child_path = prefix + (key,)
        if isinstance(value, dict):
            _attach_descriptions_to_dict(value, parser, child_path)
        elif isinstance(value, list):
            _attach_descriptions_to_list(value, parser, child_path)
        dic[key] = value
        if isinstance(key, str):
            descr = parser.explain(child_path, stdout=False)
            if descr is not None:
                dic[f"{key}-description"] = descr


def _attach_descriptions_to_material(material, parser):
    for mf, mt, section in _labelled_sections(material):
        if isinstance(section, dict):
            _attach_descriptions_to_dict(section, parser, EndfPath((mf, mt)))


def _convert_to_json(parser, sourcefile, destfile, json_dump_kwargs, explain=False):
    destfile = Path(destfile)
    try:
        if explain:
            materials = []
            for material in iter_parse_tape_file(
                sourcefile, parser=parser, on_error="raise"
            ):
                _attach_descriptions_to_material(material, parser)
                materials.append(material)
        else:
            materials = parse_tape_file(sourcefile, parser=parser, on_error="raise")
    except Exception as exc:  # noqa: BLE001
        fail_on_parse_error(
            COMMAND_NAME, sourcefile, _section_error(parser, sourcefile, exc)
        )
    # A single-material tape is written as a JSON object, a multi-material
    # tape as a JSON array of material objects (design decision D); the
    # json->endf direction tells the two apart by container type.
    # A material in the list form (e.g. of gendf) is a JSON array, so that
    # such a tape is always written as the array of its materials.
    if len(materials) == 1 and not isinstance(materials[0], list):
        payload = materials[0]
    else:
        payload = materials
    with open(destfile, "w") as f:
        json.dump(payload, f, **json_dump_kwargs)
    return 0


def _section_error(parser, sourcefile, exc):
    """The error to report for the failed parse ``exc`` of ``sourcefile``
    (see :func:`located_parse_error`)."""
    try:
        endf_file = open_endf_file(sourcefile, parser)
    except Exception:  # noqa: BLE001
        return exc
    return located_parse_error(exc, endf_file)


def _convert_to_endf(parser, sourcefile, destfile):
    with open(sourcefile, "r") as f:
        endf_data = json.load(f)
    # A JSON array is a multi-material tape, a JSON object a single
    # material; both are written through the multi-material tape writer.
    # A material of a tape is an object (the nested form) or an array of
    # its sections (the list form).
    materials = endf_data if isinstance(endf_data, list) else [endf_data]
    for material in materials:
        if isinstance(material, list):
            for section in material:
                if isinstance(section, dict):
                    sanitize_fieldname_types(section)
        else:
            sanitize_fieldname_types(material)
    write_tape_file(materials, destfile, parser=parser)
    return 0
