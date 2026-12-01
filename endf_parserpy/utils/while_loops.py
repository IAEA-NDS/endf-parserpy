############################################################
#
# Author(s):       Georg Schnabel
# Email:           g.schnabel@iaea.org
# Creation date:   2026/11/30
# Last modified:   2026/12/01
# License:         MIT
# Copyright (c) 2026 International Atomic Energy Agency (IAEA)
#
############################################################

"""The static checks of ``while [k=start] condition [lookahead=n]``.

A while loop evaluates its condition before each iteration, with the
records of its body read ahead for the current value of the loop
variable. The loop ends when the condition is false or when an element
of an array assigned in the body, which the condition uses, is missing:
the lookahead did not read it (e.g. at the SEND record), or the
dictionary does not have it when writing. Any other missing variable of
the condition is an error.

:func:`check_while_loops` applies the static checks to the parse tree
of a recipe, for both parsers, when the recipes are prepared. A while
loop

- must use in its condition at least one element of an array assigned
  in its body, with the loop variable itself as an index (``X[k]``, or
  ``X[k,j]`` with ``j`` from an enclosing loop), so that the loop ends;
- must not use the loop variable in any other form in an index of its
  condition (``X[k+1]``, ``X[k-1]``);
- must not have the variable of an enclosing loop as its loop variable;
- must not use a variable in its condition that occurs neither in a
  record or an abbreviation before the loop nor in its body (e.g. a
  misspelled name), since it can never be available.

The rule against nested lookaheads (:mod:`.lookahead_records`) applies
to the lookahead of a while loop as to that of an if statement.

The checks annotate each ``while_loop`` node with a :class:`WhileLoop`
object (attribute ``_while_loop``), which the parsers use at run time:
the arrays assigned in the body and the description of the statement
for the messages, and for the C++ generator the arrays of the body of
which the loop only ever uses the element of the current iteration
(:func:`current_index_arrays`).
"""

from endf_parserpy.recipe_parser.tree import Tree
from .lookahead_records import _describe, recipe_label


class WhileLoopError(ValueError):
    """A while loop of a recipe that violates one of the static checks."""


# the loops whose variable is in use within their body
_LOOPS = {
    "for_loop": ("for_head", "for_body"),
    "repeat_loop": ("repeat_head", "repeat_body"),
    "while_loop": ("while_head", "while_body"),
}

# the records, whose variables are assigned (or checked) when read
_RECORDS = frozenset(
    (
        "head_or_cont_line",
        "dir_line",
        "text_line",
        "intg_line",
        "list_line",
        "tab1_line",
        "tab2_line",
    )
)

# expressions in records that are not assigned: loop bounds of LIST
# loops and the number of digits of INTG records
_NOT_ASSIGNED = frozenset(("list_for_head", "ndigit_expr", "ctrl_spec"))


class WhileLoop:
    """What the parsers need of a while loop at run time.

    Attributes
    ----------
    loopvar : str
        The name of the loop variable.
    body_arrays : frozenset of str
        The names of the arrays assigned in the body (outside sections);
        a missing element of one of them in the condition ends the loop.
    statement : str
        The statement as quoted in messages, with its line.
    label : str or None
        The section of the recipe, e.g. ``MF=3/MT=1``.
    current_index_arrays : frozenset of tuple
        The arrays assigned in the body, as (name, number of indices),
        of which the loop only ever uses the element of the current
        iteration (see :func:`current_index_arrays`). The lookahead of
        the C++ code works on an empty local array for them instead of a
        copy of the elements read so far.
    """

    def __init__(self, loopvar, body_arrays, statement, label):
        self.loopvar = loopvar
        self.body_arrays = body_arrays
        self.statement = statement
        self.label = label
        self.current_index_arrays = frozenset()

    def missing_variable_message(self, varname):
        """The message of the error for a missing variable of the
        condition that is not an element of a body array, the same in
        both parsers."""
        where = "" if self.label is None else f"recipe of {self.label}: "
        return (
            f"{where}the variable {varname} in the condition of the while "
            f"statement {self.statement} is missing; only an element of an "
            "array assigned in the body of the loop may be missing, which "
            "ends the loop"
        )


def _child(node, name):
    for child in node.children:
        if isinstance(child, Tree) and child.data == name:
            return child
    return None


def _token_text(node):
    if not isinstance(node, Tree):
        return str(node)
    return "".join(_token_text(c) for c in node.children)


def _varname(extvarname):
    for child in extvarname.children:
        if not isinstance(child, Tree) and child.type == "VARNAME":
            return str(child)
    return None


def _indexquants(extvarname):
    return [c for c in extvarname.children if isinstance(c, Tree)]


def _extvarnames(node, out):
    """All extvarname nodes in node, also those in index expressions."""
    if not isinstance(node, Tree):
        return out
    if node.data == "extvarname":
        out.append(node)
    for child in node.children:
        _extvarnames(child, out)
    return out


def _is_bare_name(expr, name):
    # whether an index expression is the name itself
    tokens = []

    def collect(node):
        for child in node.children:
            if isinstance(child, Tree):
                collect(child)
            else:
                tokens.append(child)

    collect(expr)
    return len(tokens) == 1 and tokens[0].type == "VARNAME" and str(tokens[0]) == name


def _contains_name(node, name):
    if not isinstance(node, Tree):
        return node.type == "VARNAME" and str(node) == name
    return any(_contains_name(c, name) for c in node.children)


def _record_names(node, names, arrays=None):
    """Add the names of the variables in the records and abbreviations
    of node (outside sections) to ``names``, and to ``arrays`` those with
    indices whose values the records assign (top-level variables of
    fields, outside index expressions and loop bounds)."""
    if not isinstance(node, Tree):
        return
    data = node.data
    if data == "section":
        return
    if data in _RECORDS:
        for tok in _tokens(node):
            if tok.type == "VARNAME":
                names.add(str(tok))
        if arrays is not None:
            _assigned_arrays(node, arrays)
        return
    if data == "abbreviation":
        for child in node.children:
            if not isinstance(child, Tree) and child.type == "VARNAME":
                names.add(str(child))
        return
    for child in node.children:
        _record_names(child, names, arrays)


def _tokens(node):
    if not isinstance(node, Tree):
        yield node
        return
    for child in node.children:
        yield from _tokens(child)


def _assigned_arrays(node, arrays):
    if not isinstance(node, Tree) or node.data in _NOT_ASSIGNED:
        return
    if _child(node, "list_name") is not None or _child(node, "table_name") is not None:
        # the variables of the body of a named record are those of the
        # section of its name, only the fields of the header are not
        for child in node.children:
            if isinstance(child, Tree) and child.data in (
                "record_fields",
                "tab1_fields",
                "tab2_fields",
            ):
                fields = child if child.data == "record_fields" else None
                if fields is None:
                    fields = _child(child, "record_fields")
                _assigned_arrays(fields, arrays)
        return
    if node.data == "extvarname":
        if _indexquants(node):
            arrays.add(_varname(node))
        # the variables of the indices are not assigned
        return
    for child in node.children:
        _assigned_arrays(child, arrays)


class _Checker:

    def __init__(self, recipe, label):
        self.recipe_lines = None if recipe is None else recipe.splitlines()
        self.label = label
        self.loops = []

    def error(self, message):
        where = "" if self.label is None else f"recipe of {self.label}: "
        raise WhileLoopError(where + message)

    def describe(self, node):
        return _describe(node, self.recipe_lines)

    def walk(self, node, known):
        """Walk the statements of node; ``known`` is the set of the names
        that occur in records and abbreviations before the current
        statement, in its scope or an enclosing one."""
        for child in node.children:
            if not isinstance(child, Tree):
                continue
            data = child.data
            if data == "section":
                self.walk(child, set(known))
                continue
            if data in _LOOPS:
                head_name, body_name = _LOOPS[data]
                head = _child(child, head_name)
                body = _child(child, body_name)
                varname = self.loopvar(child, head)
                if data == "while_loop":
                    self.check(child, head, body, varname, known)
                self.loops.append((varname, head))
                self.walk(body, known)
                self.loops.pop()
                continue
            if data in _RECORDS or data == "abbreviation":
                _record_names(child, known)
                continue
            self.walk(child, known)

    @staticmethod
    def loopvar(loop, head):
        if loop.data == "for_loop":
            node = head
        else:
            node = _child(head, loop.data.replace("_loop", "_varassign"))
            if node is None:
                # repeat without loop variable
                return None
        for child in node.children:
            if not isinstance(child, Tree) and child.type == "VARNAME":
                return str(child)
        return None

    def check(self, loop, head, body, k, known):
        statement = self.describe(head)
        for varname, outer in self.loops:
            if varname == k:
                self.error(
                    f"the loop variable {k} of the while statement {statement} "
                    "is already the variable of the enclosing loop "
                    f"{self.describe(outer)}"
                )
        body_names = set()
        body_arrays = set()
        _record_names(body, body_names, body_arrays)
        condition = _child(head, "if_head")
        has_element = False
        for ext in _extvarnames(condition, []):
            for iq in _indexquants(ext):
                if _is_bare_name(iq, k):
                    if _varname(ext) in body_arrays:
                        has_element = True
                elif _contains_name(iq, k):
                    self.error(
                        f"the condition of the while statement {statement} "
                        f"uses the loop variable {k} in the index "
                        f"{_token_text(iq)} of {_token_text(ext)}; an index "
                        f"with the loop variable must be {k} itself"
                    )
        if not has_element:
            self.error(
                f"the condition of the while statement {statement} uses no "
                "element of an array assigned in the body of the loop with "
                f"the loop variable {k} as an index (e.g. X[{k}]), which "
                "ends the loop when it is missing"
            )
        loopvars = {v for v, _ in self.loops} | {k}
        for tok in _tokens(condition):
            if tok.type != "VARNAME":
                continue
            name = str(tok)
            if name in loopvars or name in known or name in body_names:
                continue
            if name in ("MAT", "MF", "MT"):
                continue
            self.error(
                f"the variable {name} in the condition of the while statement "
                f"{statement} occurs neither in a record before the loop nor "
                "in its body"
            )
        loop._while_loop = WhileLoop(k, frozenset(body_arrays), statement, self.label)
        self.found.append(loop._while_loop)


def check_while_loops(tree, recipe=None, label=None):
    """Apply the static checks to the while loops of a recipe.

    Parameters
    ----------
    tree : Tree
        The parse tree of a recipe.
    recipe : str, optional
        The text of the recipe, to quote the statements in the messages.
    label : str, optional
        The section of the recipe, e.g. ``MF=3/MT=1``.

    Returns
    -------
    list of WhileLoop
        The while loops of the recipe, in the order of the recipe. Each
        ``while_loop`` node is annotated with its object (attribute
        ``_while_loop``).

    Raises
    ------
    WhileLoopError
        At the first while loop that violates a check.
    """
    if recipe is not None and "while" not in recipe:
        # no while loop (the walk collects the names of all records)
        return []
    checker = _Checker(recipe, label)
    checker.found = []
    checker.walk(tree, {"MAT", "MF", "MT"})
    _annotate_current_index_arrays(tree)
    return checker.found


def _key(extvarname):
    return (_varname(extvarname), len(_indexquants(extvarname)))


def _assigned_keys(node, keys):
    # the arrays assigned in the records of node (see _assigned_arrays),
    # as (name, number of indices)
    if not isinstance(node, Tree):
        return
    if node.data == "section":
        return
    if node.data in _RECORDS:
        arrays = set()
        _assigned_arrays(node, arrays)
        for ext in _extvarnames(node, []):
            if _varname(ext) in arrays and _indexquants(ext):
                keys.add(_key(ext))
        return
    for child in node.children:
        _assigned_keys(child, keys)


def _bare_name(expr):
    # the name if an index expression is a name, otherwise None
    tokens = list(_tokens(expr))
    if len(tokens) == 1 and tokens[0].type == "VARNAME":
        return str(tokens[0])
    return None


class _ScopeWalk:
    """The nodes of a scope (the recipe or a section) in the order of the
    recipe, with the while loops of the scope (not those of the sections
    within it), the span of their nodes and the loops around them."""

    def __init__(self, scope):
        self.nodes = []
        self.whiles = []
        self.visit(scope, [], False)

    def visit(self, node, loops, nested):
        start = len(self.nodes)
        self.nodes.append(node)
        entry = None
        if node.data == "while_loop" and not nested:
            entry = [node, start, None, list(loops)]
            self.whiles.append(entry)
        inner = loops
        if node.data in _LOOPS:
            inner = loops + [node]
        for child in node.children:
            if isinstance(child, Tree):
                self.visit(child, inner, nested or child.data == "section")
        if entry is not None:
            entry[2] = len(self.nodes)


def _scopes(node, out):
    # the recipe and its sections
    if isinstance(node, Tree):
        if node.data == "section":
            out.append(node)
        for child in node.children:
            _scopes(child, out)
    return out


def _uses_only_current_element(key, k, walk, start, end, loopvars, abbrevs):
    # whether the array key occurs within the loop (condition and body)
    # only with the indices loopvars (in some order) followed by k, and
    # outside of it only after it, if no loop of the scope encloses it
    pos = len(loopvars)
    if None in loopvars or len(set(loopvars)) != pos or key[1] <= pos:
        return False
    prefix = None
    for i, node in enumerate(walk.nodes):
        if node.data != "extvarname" or _key(node) != key:
            continue
        if i < start:
            return False
        if i >= end:
            if loopvars:
                return False
            continue
        indexquants = _indexquants(node)
        names = [_bare_name(iq) for iq in indexquants[:pos]]
        if _bare_name(indexquants[pos]) != k:
            return False
        if prefix is None:
            prefix = names
        if names != prefix or set(names) != set(loopvars):
            return False
    # an abbreviation outside of the loop may be expanded within it
    return not any(_key(ext) == key for ext in abbrevs)


def current_index_arrays(tree):
    """Find the arrays whose elements of earlier iterations a while loop
    never uses.

    For each while loop with loop variable ``k``, an array ``X`` assigned
    in its body qualifies if

    - every occurrence of ``X`` (with the same number of indices) in the
      condition and the body of the loop has ``k`` itself as an index,
      preceded by the variables of the loops of the scope around the
      while loop, in the same order in all occurrences, e.g. ``X[k,i]``,
      ``X[j,k]`` within ``for j``, but not ``X[k-1]``, ``X[1]`` or
      ``X[N,k]``;
    - ``X`` does not occur elsewhere in the scope (the recipe or the
      section) before the loop, nor after it if a loop of the scope
      encloses it, nor in an abbreviation outside of the loop.

    Within an execution of the loop, an iteration then never finds an
    element of an earlier one, and each execution of the loop has its
    own leading indices, so that the element of the current iteration
    does not exist before its lookahead. A lookahead that starts from an
    empty array therefore reads and checks the same values as one that
    starts from a copy of the array.

    Returns a dictionary of the ``while_loop`` nodes (by id) to the
    frozensets of (name, number of indices) of their arrays.
    """
    abbrevs_by_node = {}
    for node in _iter_nodes(tree):
        if node.data == "abbreviation":
            abbrevs_by_node[id(node)] = _extvarnames(node, [])
    ret = {}
    for scope in _scopes(tree, [tree]):
        walk = _ScopeWalk(scope)
        for loop, start, end, loops in walk.whiles:
            head = _child(loop, "while_head")
            k = _Checker.loopvar(loop, head)
            loopvars = [
                _Checker.loopvar(lp, _child(lp, _LOOPS[lp.data][0])) for lp in loops
            ]
            inside = {id(n) for n in walk.nodes[start:end]}
            abbrevs = [
                ext
                for node_id, exts in abbrevs_by_node.items()
                if node_id not in inside
                for ext in exts
            ]
            keys = set()
            _assigned_keys(_child(loop, "while_body"), keys)
            ret[id(loop)] = frozenset(
                key
                for key in keys
                if _uses_only_current_element(
                    key, k, walk, start, end, loopvars, abbrevs
                )
            )
    return ret


def _annotate_current_index_arrays(tree):
    found = current_index_arrays(tree)
    for node in _iter_nodes(tree):
        if node.data == "while_loop" and hasattr(node, "_while_loop"):
            node._while_loop.current_index_arrays = found[id(node)]


def attach_while_loops(tree, while_loops):
    """Annotate the ``while_loop`` nodes of a transformed copy of a parse
    tree with the objects returned by :func:`check_while_loops` for the
    original tree, in the same order."""
    nodes = [n for n in _iter_nodes(tree) if n.data == "while_loop"]
    if len(nodes) != len(while_loops):
        raise IndexError("the trees have different numbers of while loops")
    for node, info in zip(nodes, while_loops):
        node._while_loop = info


def _iter_nodes(node):
    # in the order of the recipe
    if not isinstance(node, Tree):
        return
    yield node
    for child in node.children:
        yield from _iter_nodes(child)


def check_recipe_dict_while_loops(tree_dic, recipes=None):
    """Apply :func:`check_while_loops` to the parse trees of a dictionary
    of recipes (as returned by ``get_recipe_parsetree_dic``), with the
    texts ``recipes`` for the messages. Return the number of while loops
    checked."""
    num = 0
    for mf, entry in tree_dic.items():
        texts = recipes.get(mf) if recipes is not None else None
        if isinstance(entry, Tree):
            text = texts if isinstance(texts, str) else None
            num += len(check_while_loops(entry, text, recipe_label(mf)))
            continue
        for mt, tree in entry.items():
            text = texts.get(mt) if isinstance(texts, dict) else None
            text = text if isinstance(text, str) else None
            num += len(check_while_loops(tree, text, recipe_label(mf, mt)))
    return num
