############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2026/11/30
# Last modified:   2026/11/30
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""The records of a lookahead and the rule against nested lookaheads.

``if ... [lookahead=n]`` reads the first n record units of its body ahead
at run time, in both parsers, and so does ``while [k=start] condition
[lookahead=n]`` before each iteration: a HEAD, CONT, DIR, TEXT, INTG, SEND or
STOP record counts 1, a LIST, TAB1 or TAB2 record counts 2 (header and
body). These are the records of the lookahead. Record loops may be
within them; a loop stops once the units are used up.

A lookahead statement must not be within the records of another
lookahead: neither before the n units of the outer one are used up,
counted along the recipe, nor anywhere after a record loop that begins
within them, as the number of its iterations is not known. An if
clause within the records counts the units of the branch that uses the
fewest, so that a lookahead after it is rejected if it may be within
them. :func:`check_lookahead_nesting` applies this rule to the parse
tree of a recipe, for both parsers, when the recipes are prepared.
"""

from endf_parserpy.recipe_parser.tree import Tree


class NestedLookaheadError(ValueError):
    """A lookahead statement within the records of another lookahead."""


# the units counted for a record
RECORD_UNITS = {
    "head_or_cont_line": 1,
    "dir_line": 1,
    "text_line": 1,
    "intg_line": 1,
    "send_line": 1,
    "stop_line": 1,
    "list_line": 2,
    "tab1_line": 2,
    "tab2_line": 2,
}

# the record loops and the names of their bodies
RECORD_LOOPS = {
    "for_loop": "for_body",
    "repeat_loop": "repeat_body",
    "while_loop": "while_body",
}

# the nodes whose children are statements (or contain them)
_CONTAINERS = frozenset(
    (
        "endf_recipe",
        "code_token",
        "endf_line",
        "section",
        "section_body",
        "if_body",
    )
)


def _child(node, name):
    for child in node.children:
        if isinstance(child, Tree) and child.data == name:
            return child
    return None


def _first_line(node):
    for child in node.children:
        if isinstance(child, Tree):
            line = _first_line(child)
        else:
            line = getattr(child, "line", None)
        if line is not None:
            return line
    return None


def _literal_units(lookahead_option):
    # n is a literal integer; any other expression counts as unknown
    tokens = []

    def collect(node):
        for child in node.children:
            if isinstance(child, Tree):
                collect(child)
            else:
                tokens.append(str(child))

    collect(_child(lookahead_option, "expr"))
    try:
        return int("".join(tokens))
    except ValueError:
        return None


class _Lookahead:
    """A lookahead whose records are being walked: the statement, and the
    units left, ``None`` once they are unknown (after a record loop)."""

    def __init__(self, statement, left):
        self.statement = statement
        self.left = left

    def within(self):
        return self.left is None or self.left > 0


def _describe(statement, recipe_lines):
    line = _first_line(statement)
    text = None
    if recipe_lines is not None and line is not None and line <= len(recipe_lines):
        text = recipe_lines[line - 1].split("#", 1)[0].strip()
    if not text:
        text = statement.data.replace("_", " ")
    if line is None:
        return f"`{text}`"
    return f"`{text}` (line {line})"


def _walk(node, outer, report):
    """Walk the statements of ``node`` and return the units left of the
    lookahead ``outer`` (``None`` if not within a lookahead). ``report``
    is called with each lookahead statement and the statement of the
    lookahead it is within, or None."""
    left = None if outer is None else outer.left
    for child in node.children:
        if not isinstance(child, Tree):
            continue
        name = child.data
        within = outer is not None and (left is None or left > 0)
        if name in RECORD_UNITS:
            if within and left is not None:
                left = max(0, left - RECORD_UNITS[name])
        elif name == "while_loop":
            # a lookahead statement and a record loop: its records are
            # the first n units of its body, read before each iteration
            head = _child(child, "while_head")
            report(head, outer.statement if within else None)
            if within:
                left = None
            option = _child(head, "lookahead_option")
            body = _child(child, RECORD_LOOPS[name])
            _walk(body, _Lookahead(head, _literal_units(option)), report)
        elif name in RECORD_LOOPS:
            if within:
                left = None
            inner = None if outer is None else _Lookahead(outer.statement, left)
            _walk(_child(child, RECORD_LOOPS[name]), inner, report)
        elif name == "if_clause":
            lefts = []
            has_else = False
            for statement in child.children:
                if not isinstance(statement, Tree):
                    continue
                body = _child(statement, "if_body")
                if statement.data == "else_statement":
                    has_else = True
                option = _child(statement, "lookahead_option")
                if option is not None:
                    report(statement, outer.statement if within else None)
                    # the records of this lookahead; the outer one has
                    # no units left here or is none
                    _walk(body, _Lookahead(statement, _literal_units(option)), report)
                    lefts.append(left)
                elif outer is None:
                    _walk(body, None, report)
                else:
                    lefts.append(_walk(body, _Lookahead(outer.statement, left), report))
            if outer is not None:
                if not has_else:
                    lefts.append(left)
                left = None if None in lefts else max(lefts)
        elif name in _CONTAINERS:
            if outer is None:
                _walk(child, None, report)
            else:
                left = _walk(child, _Lookahead(outer.statement, left), report)
    return left


def check_lookahead_nesting(tree, recipe=None, label=None):
    """Check that no lookahead is within the records of another one.

    Parameters
    ----------
    tree : Tree
        The parse tree of a recipe.
    recipe : str, optional
        The text of the recipe, to quote the statements in the message.
    label : str, optional
        The section of the recipe, e.g. ``MF=3/MT=1``.

    Returns
    -------
    int
        The number of lookahead statements checked.

    Raises
    ------
    NestedLookaheadError
        At the first lookahead statement within the records of another
        lookahead.
    """
    recipe_lines = None if recipe is None else recipe.splitlines()
    num = 0

    def report(inner, outer):
        nonlocal num
        num += 1
        if outer is None:
            return
        where = "" if label is None else f"recipe of {label}: "
        raise NestedLookaheadError(
            f"{where}the lookahead statement {_describe(inner, recipe_lines)} "
            f"is within the records of the lookahead statement "
            f"{_describe(outer, recipe_lines)}; a lookahead must not come "
            "before the n record units of another lookahead are used up, "
            "nor after a record loop that begins within them"
        )

    _walk(tree, None, report)
    return num


def recipe_label(mf, mt=None):
    """The label of a recipe in the messages, e.g. ``MF=3/MT=1``; ``mt``
    is None or -1 for the recipe of all sections of an MF."""
    if mt is None or mt == -1:
        return f"MF={mf}"
    return f"MF={mf}/MT={mt}"


def check_recipe_dict_lookahead_nesting(tree_dic, recipes=None):
    """Apply :func:`check_lookahead_nesting` to the parse trees of a
    dictionary of recipes (as returned by ``get_recipe_parsetree_dic``),
    with the texts ``recipes`` for the messages. Return the number of
    lookahead statements checked."""
    num = 0
    for mf, entry in tree_dic.items():
        texts = recipes.get(mf) if recipes is not None else None
        if isinstance(entry, Tree):
            text = texts if isinstance(texts, str) else None
            num += check_lookahead_nesting(entry, text, recipe_label(mf))
            continue
        for mt, tree in entry.items():
            text = texts.get(mt) if isinstance(texts, dict) else None
            text = text if isinstance(text, str) else None
            num += check_lookahead_nesting(tree, text, recipe_label(mf, mt))
    return num
