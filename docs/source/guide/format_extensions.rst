.. _guide_format_extension:

Extending the ENDF-6 Format
===========================

endf-parserpy leverages
:ref:`ENDF-6 recipe files <endf6_recipe_sec>`
for reading and writing ENDF-6 files.
These recipe files are written in a
formal language described in
detail in `this ArXiv preprint
<https://arxiv.org/abs/2312.08249>`_.
This approach enables the addition of support
for format extensions by
updating these recipe files.
The Python source code of endf-parserpy
doesn't need to be touched.

In this tutorial, we want to demonstrate
this approach by including a format
extension to enable the storage
of covariance matrices relying on the
decomposition ``C = S A S^T``.
Therefore, we want to extend the format
to support the storage of two matrices
``S`` and ``A`` in an MF33 section.

As a first step, we retrieve all
ENDF-6 recipes used by endf-parserpy:

.. code:: python

    from endf_parserpy.endf_recipes.endf6_ext import endf_recipe_dictionary

The variable ``endf_recipe_dictionary`` contains a dictionary
with all the available recipes.
If a recipe applies to all MT sections of an MF section, it
is directly stored under an integer key given by the MF number.
This is the case for the MF33 section, so we can print the corresponding
`MF33 recipe <https://github.com/IAEA-NDS/endf-parserpy/blob/main/endf_parserpy/endf_recipes/endf6/endf_recipe_mf33.py>`_:

.. code:: python

   print(endf_recipe_dictionary[33])


We reproduce the output for the part of the recipe
that is concerned with the different representations
of covariance matrices within an *NI-type subsection*,
see :endf6manpage:`301`:

.. code:: text

	if LB>=0 and LB<=4 [lookahead=1]:
		[MAT,33,MT/ 0.0, 0.0, LT, LB, 2*NP, NP/
			{Ek[k] , Fk[k]}{k=1 to (NP-LT)}
			{El[k] , Fl[k]}{k=1 to LT} ]LIST

	elif LB==5 and LS==0 [lookahead=1]:

		 ...

	elif LB==5 and LS==1 [lookahead=1]:

		 ...

	elif LB==6 [lookahead=1]:

		 ...

	elif (LB==8 or LB==9) and LT==0 [lookahead=1]:

		 ...

	endif


We can assign our format extension to a new ``LB`` number
and include the associated ENDF record specifications
in an additional if-branch. Choosing ``LB=10``, here
is a possible form of the additional branch:

.. code:: python

    format_extension = """

    elif LB==10 [lookahead=1]:
        numel := NE + (NE-1)*M + M*M
        [MAT, 33, MT / 0.0, 0.0, NE, LB, numel, M /
            { E[i] }{ i=1 to NE},
            {{ S[i,j] }{ i=1 to NE-1 }}{ j=1 to M },
            {{ A[i,j] }{ i=1 to M  }}{ j=1 to M }
        ] LIST

    """

The notation ``numel := ...`` introduces a
name for an expression that can be used
as an abbreviation in record specifications.

.. note::

   Expressions in recipes are evaluated exactly by both
   :class:`~endf_parserpy.EndfParserPy` and :class:`~endf_parserpy.EndfParserCpp`.
   Integers and decimal literals are exact numbers (``0.1`` denotes
   exactly 1/10), and a division of exact numbers gives an exact
   fraction, e.g. ``2*(N/4)`` is 3 for ``N=6``. Only where an integer
   is needed (an integer field, a loop bound, an index) must the value
   of an expression be an integer. Values of float fields are floats,
   and arithmetic with a float gives a float. The result of a modulo
   operation has the sign of the divisor, e.g. ``(5-7)%6`` is 4.
   A field can be solved for a variable that appears once in its
   expression, e.g. ``N`` in ``2*N/3``; if the field is an integer
   field, the solution must be an integer.

We can now include this additional representation
option into the ENDF-6 recipe dictionary:

.. code:: python

    from copy import deepcopy
    import re
    import numpy as np
    mf33_recipe = endf_recipe_dictionary[33]
    m = re.search(r'elif.*LB==8(.|\n)*?endif', mf33_recipe, re.MULTILINE)
    inspos = m.span()[1] - len('endif')
    new_mf33_recipe = mf33_recipe[:inspos] + format_extension + mf33_recipe[inspos:]
    new_recipe_dictionary = deepcopy(endf_recipe_dictionary)
    new_recipe_dictionary[33] = new_mf33_recipe

This code snippet finds the last ``elif ... endif`` part
by regular expression matching and then introduces the
string with the format extension just before the word ``endif``.
We could have achieved the same by copy-pasting the
complete recipe specification into a text editor and
insert the format extension manually at the correct location.

To make :class:`~endf_parserpy.EndfParserPy` aware
of the format extension, we need to pass the ``recipes`` argument
with the updated ENDF recipe dictionary to its constructor:

.. code:: python

   from endf_parserpy import EndfParserPy
   parser = EndfParserPy(recipes=new_recipe_dictionary)


For the sake of illustration, let's create an
MF33/MT1 section making use of the format extension.
We can adopt a large of part of the set up from the
tutorial that covered the creation of an ENDF-6 file,
more precisely the :ref:`section that covered the
creation of MF33/MT1 <creating_mf33_mt1_sec>`.

The following code snippet sets up the generic part
specifying that we want to have one *NI-type subsection*:

.. code:: python

    from endf_parserpy import EndfDict
    endf_dict = EndfDict()
    endf_dict['33/1'] = {}
    endf_dict['33/1/MAT'] = 2625
    endf_dict['33/1/ZA'] = 26054
    endf_dict['33/1/AWR'] = 53.47625
    endf_dict['33/1/MTL'] = 0
    endf_dict['33/1/NL'] = 1
    endf_dict['33/1/subsection[1]'] = {}
    endf_dict['33/1/subsection[1]/XMF1'] = 0.0
    endf_dict['33/1/subsection[1]/XLFS1'] = 0.0
    endf_dict['33/1/subsection[1]/MAT1'] = 2625
    endf_dict['33/1/subsection[1]/MT1'] = 1
    endf_dict['33/1/subsection[1]/NC'] = 0
    endf_dict['33/1/subsection[1]/NI'] = 1


The next part is concerned with the representation
of the covariance matrix and we use here our
newly introduced ``LB=10`` option with some
dummy data for the energies ``E`` and the two
matrices ``S`` and ``A``:

.. code:: python

    energies = np.linspace(1, 10, 5)
    NE = len(energies)
    M = 2
    myS = np.full((NE-1, M), 1.)
    myA = np.full((M, M), 2.)

    endf_dict['33/1/subsection[1]/ni_subsection[1]/LB'] = 10
    endf_dict['33/1/subsection[1]/ni_subsection[1]/NE'] = NE
    endf_dict['33/1/subsection[1]/ni_subsection[1]/M'] = M

    endf_dict['33/1/subsection[1]/ni_subsection[1]/E'] = \
       {k: v for k, v in enumerate(energies, start=1)}

    endf_dict['33/1/subsection[1]/ni_subsection[1]/S'] = {}
    S = endf_dict['33/1/subsection[1]/ni_subsection[1]/S']
    for k in range(1, NE):
        for kp in range(1, M+1):
            S[k, kp] = float(myS[k-1, kp-1])

    endf_dict['33/1/subsection[1]/ni_subsection[1]/A'] = {}
    A = endf_dict['33/1/subsection[1]/ni_subsection[1]/A']
    for k in range(1, M+1):
        for kp in range(1, M+1):
            A[k, kp] = float(myA[k-1, kp-1])


Finally, we add the tape head (TPID record, see
:ref:`the tutorial on the creation of an ENDF-6 file <creating_tpid_sec>`)
and output the data in the ENDF-6 format:

.. code:: python

   endf_dict['0/0/MAT'] = 1
   endf_dict['0/0/TAPEDESCR'] = 'a file with an MF33 format extension'
   parser.writefile('output.endf', endf_dict)

Without the tape head, ``writefile`` raises a :exc:`RuntimeError`
(``no tape identification (TPID) record written``), unless the parser
is created with ``ignore_missing_tpid=True``.


Once you understand the `formal ENDF format description language
<https://arxiv.org/abs/2312.08249>`_,
you can quickly bend the format in any way you want to
test your ENDF-6 format extension proposals.

Format extensions provided via the ``recipes`` argument are
interpreted by :class:`~endf_parserpy.EndfParserPy` at run time.
To read and write an extended format at the speed of the C++
backend, the recipes can be added to the package as a new format
flavor, which :class:`~endf_parserpy.EndfParserCpp` can then use (see
:ref:`adding_recipe_flavor_sec`), or the same recipe dictionary can be
compiled into a standalone C++ parser module (see
:ref:`generating_cpp_code_sec`).


.. _lookahead_sec:

Conditions with a lookahead
---------------------------

The branches of the MF33 recipe above are chosen by ``LB``, which is a
field of the first record of each branch. An if statement can only use
variables read before it, unless it has the lookahead option
``[lookahead=n]``. When reading, the parser then reads the first ``n``
record units of the branch ahead, with lenient checks, evaluates the
condition with the variables read, and goes back to read the branch
chosen. A HEAD, CONT, DIR, TEXT or INTG record counts 1, a LIST, TAB1
or TAB2 record counts 2, its header and its body. With
``[lookahead=1]``, the parser reads the fields of the header of a LIST
record (``LB``, ``LS``, ``NE``, ...), but not its values.

Both parsers count the units at run time, along the records read.
Record loops (``for``, ``repeat``) may be within them: a loop stops
once the units are used up, a ``repeat`` loop without evaluating its
``until`` condition, and an if clause within them reads the branch of
its condition. In this example, the lookahead reads ``NE`` and ``W[1]``,
but not ``W[2]``:

.. code:: text

    if W[1] > 0 [lookahead=2]:
        [MAT, 33, MT/ 0.0, 0.0, NE, 0, 0, 0] CONT
        for i=1 to NE:
            [MAT, 33, MT/ 0.0, 0.0, W[i], 0, 0, 0] CONT
        endfor
    endif

The condition of a lookahead may only use variables read before the
statement or within its ``n`` units, so that reading gives the branch
that was written. A variable not read makes a comparison false when
reading. When writing, there is no lookahead: both parsers evaluate the
condition directly with the values in the dictionary, and a variable
missing from it makes a comparison false. An integer variable accepts a
float with an integral value, e.g. ``2.0``, as in a field. A condition
with a variable beyond the ``n`` units, e.g. ``W[2]`` above, may
therefore be true when the dictionary is written and false when the
file is read again.

With ``array_type="list"`` or ``"numpy"``, the first element accessed
at a level of an array is taken as the element with the first index of
that level, also when it is accessed by a condition when writing. The
condition should therefore use the first element of each level of an
array of the branch, e.g. ``X[1]`` for elements written from ``X[1]``
on. With ``W[2]`` above, both parsers fail to write such data.

Lookaheads cannot be nested: a lookahead statement must not come
within the records of another lookahead, that is, before its ``n``
units are used up, or anywhere after a record loop that begins within
them, as the number of its iterations is not known. Of the branches of
an if clause within the records, the one with the fewest units is
counted. A lookahead after the records of another one is allowed, as
here after the CONT record:

.. code:: text

    if A > 0 [lookahead=1]:
        [MAT, 33, MT/ 0.0, 0.0, A, 0, 0, 0] CONT
        if B > 0 [lookahead=1]:
            [MAT, 33, MT/ 0.0, 0.0, B, 0, 0, 0] CONT
        endif
    endif

Both parsers check this rule when they are created and raise a
``NestedLookaheadError``, a :exc:`ValueError`, that names the recipe
and the two statements.

A condition decides the branch from the file when reading and from the
dictionary when writing. A recipe gives the same branch in both
directions if its conditions follow these rules:

- Each variable of a condition is read before the statement, or within
  the ``n`` units of its lookahead, and every branch that assigns the
  variable reads it from the same field of the same record, as each
  branch of the MF33 recipe reads ``LB`` from the same field. A variable
  that another branch reads from another field may be stored with a
  value that selects another branch when the dictionary is written.
- Branches are selected by integer variables, such as the flags of the
  ENDF-6 format. A float compared with a threshold is written with a
  limited number of digits and may compare differently when the file is
  read again.
- The conditions of consecutive ``while`` loops (see
  :ref:`while_loop_sec`) exclude each other, e.g. ``== 0`` and
  ``> 0``, so that each record belongs to one run.


.. _while_loop_sec:

Loops that test before each iteration
-------------------------------------

Some sections have a run of records whose number is given nowhere and
which ends where the next record has another form. A ``for`` loop needs
the number of iterations, a ``repeat`` loop tests the record just read
and so cannot stop before a record of another kind, and an if statement
with lookahead decides once. The ``while`` loop tests a condition before
each iteration, with a lookahead:

.. code:: text

    while [VARNAME=expr] condition [lookahead=n]:
        statements
    endwhile

Both brackets are mandatory. The loop variable ``VARNAME`` starts at the
value of ``expr``. The condition has the syntax of the condition of an
if statement, and ``n`` is a literal integer, as for an if statement.

**Reading.** Before each iteration, the parser reads the body ahead with
the current value of the loop variable, as the lookahead of an if
statement does: the first ``n`` record units, with lenient checks,
counted at run time, and all changes are undone afterwards. A record of
another section, e.g. the SEND record, also ends this lookahead. The
condition is then evaluated with the variables read. If it is true, the
body is read, the loop variable is increased by 1 and the next
iteration is tested; otherwise the loop ends. The loop may have no
iterations; the arrays of its body are then absent from the dictionary,
as for a ``for`` loop without iterations. After the loop, the loop
variable is not defined, as after a ``repeat`` loop.

**Writing.** Before each iteration, the condition is evaluated with
the dictionary for the current value of the loop variable, without a
lookahead, as that of an if statement.

**Missing variables.** An element of an array assigned in the body that
the condition uses and that is missing ends the loop: the lookahead did
not read it, e.g. at the SEND record or at the end of the data, or the
dictionary does not have it. Any other missing variable of the
condition is an error, when reading and when writing, in both parsers,
e.g. a scalar read in a branch of an if clause that was not taken, or an
array that the body does not assign. The message names the variable and
the while statement.

**Static checks.** Both parsers check the while loops of the recipes
when they are created and raise a ``WhileLoopError``, a
:exc:`ValueError`, with the same message, if

- the condition uses no element of an array assigned in the body with
  the loop variable itself as an index, e.g. ``X[k]``, or ``X[k,j]``
  with ``j`` from an enclosing loop; such an element ends the loop;
- an index in the condition contains the loop variable in another form,
  e.g. ``X[k+1]`` or ``X[k-1]``;
- the loop variable is the variable of an enclosing loop;
- a variable of the condition occurs neither in a record or an
  abbreviation before the loop nor in its body, e.g. a misspelled name.

The lookahead of a while loop follows the rule above: it must not be
within the records of another lookahead, and no other lookahead may be
within its records, i.e. within the first ``n`` units of its body.

As an example, a section with a run of LIST records with ``L2 = 0``
followed by a run of LIST records with ``L2 > 0``, neither of whose
numbers is given in the file:

.. code:: text

    [MAT, 6, MT/ ZA, AWR, NL, NZ, 0, 0] HEAD
    while [k=1] IGA[k] == 0 [lookahead=1]:
        [MAT, 6, MT/ TEMP, 0.0, 2, IGA[k], NL*NZ*2, IGP[k]/
            {{FA[k,iz,il]}{il=1 to NL}}{iz=1 to NZ}
            {{PA[k,iz,il]}{il=1 to NL}}{iz=1 to NZ} ] LIST
    endwhile
    while [i=1] IGB[i] > 0 [lookahead=1]:
        [MAT, 6, MT/ TEMP, 0.0, NG[i], IGB[i], NL*NZ*NG[i], IG[i]/
            {{{M[i,ig,iz,il]}{il=1 to NL}}{iz=1 to NZ}}{ig=1 to NG[i]} ] LIST
    endwhile
    SEND

The first loop ends at the first record with ``IGA[k]`` not 0, which
the second loop reads, and the second loop ends at the SEND record.

A ``repeat`` loop gets no lookahead option: it tests after each
iteration, so it runs at least once, and a run that may be empty would
need an if statement with lookahead around it; the lookahead of the
``until`` condition would then be within the records of that if
statement, which the rule above rejects, and the condition would have
to be written twice, once for the next value of the loop variable.

When reading with :class:`~endf_parserpy.EndfParserCpp`, the lookahead
of an iteration takes the same time whatever the number of iterations
before it, as it starts from empty arrays for the arrays of the body.
This needs that the loop uses each such array only with the loop
variable as an index, e.g. ``X[k]`` or ``X[k,i]`` (``X[j,k]`` in a
``for`` loop over ``j``), and that the array occurs neither before the
loop nor after it within a loop around it. Otherwise, e.g. if the body
uses ``X[k-1]``, the lookahead works on a copy of the array, and the
time of a run grows with the square of its length.

When writing with ``check_arrays=True``,
:class:`~endf_parserpy.EndfParserPy` reports elements of the arrays of
the body after the end of the loop as not accessed, e.g. ``PA[3]`` if
``IGA[3]`` is 5. :class:`~endf_parserpy.EndfParserCpp` has no such
check: it writes the records up to the end of the loop without an
error, as for any other record.


.. _tape_structure_sec:

The tape structure of a custom format
-------------------------------------

The recipes describe the content of the sections. How the sections of a
material are framed and arranged is the *tape structure* of a format:
where SEND and FEND records are, whether the MF and MT numbers are in
ascending order, whether a section may occur more than once in a
material, and the form in which ``parse`` returns a material. It is
given as a dictionary of plain values; the empty dictionary, the
default, is the structure of ENDF-6, which all flavors except ``gendf``
have. A rule at the top level applies to all sections and can be
overridden for the sections of an MF (``"mf"``) or for one section
(``"section"``); the most specific entry applies:

.. code:: python

   tape_structure = {
       "mf_order": "free",      # the order of the file, not ascending MF
       "mt_order": "free",      # nor ascending MT within an MF
       "repeat": True,          # a section MF/MT may occur several times
       "fend": False,           # no FEND records ...
       "mf": {1: {"fend": True}},               # ... except after MF1
       "section": {(1, 451): {"send": False}},  # no SEND after MF1/MT451
       "material_form": "list",                 # parse returns a list
       "end_record_fill": "blank",              # blank end records
   }
   parser = EndfParserPy(recipes=my_recipes, tape_structure=tape_structure)

This is the tape structure of the ``gendf`` flavor. A recipe ends with
``SEND`` if and only if the tape structure has a SEND record after its
sections; otherwise the parser raises a ``ValueError`` when it is
created. Like ``fend``, ``send`` can also be given at the top level and
per MF: ``{"send": False}`` is a format without any SEND records, whose
recipes all end without ``SEND``. A section without a SEND record ends
with the last record of its recipe, and a further line of the section is
an error. Two copies of the same section directly after each other then
cannot be told apart and are an error, unless another record separates
them. The rules, their values and the levels at which they can be given
are described in :class:`~endf_parserpy.TapeStructure`.

A material can be the nested dictionary ``{MF: {MT: section}}`` or the
**list of its sections** in the order of the file, the tape head first.
``material_form`` of both parsers selects the form that ``parse``
returns (``None``: the form of the tape structure); ``write`` accepts
both and generates the end records by the tape structure. The functions
:func:`~endf_parserpy.to_list_form`, :func:`~endf_parserpy.to_dict_form`
and :func:`~endf_parserpy.section_label` convert between the forms; the
nested form cannot hold two sections with the same MF and MT numbers.
