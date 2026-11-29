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


Loops that end by reading ahead
-------------------------------

The number of records of a ``repeat`` loop need not be known: the loop
ends when the condition after ``until`` is true. Usually this condition
refers to the record just read, e.g. ``until IG[i] == NGI``. If the end
of a block of records can only be recognized from the next record, the
condition can be given a lookahead, as an ``if`` statement:

.. code:: text

    if KA[1] == 0 [lookahead=1]:
        repeat [k=1]:
            [MAT, 3, MT/ 0.0, 0.0, KA[k], 0, 1, IDA[k]/ A[k]] LIST
        until IDA[k] == NLAST or KA[k+1] != 0 [lookahead=1]
    endif
    if KB[1] > 0 [lookahead=1]:
        repeat [i=1]:
            [MAT, 3, MT/ 0.0, 0.0, KB[i], 0, 1, IDB[i]/ B[i]] LIST
        until IDB[i] == NLAST
    endif

When reading, the body of the loop is executed once more for the next
value of the loop variable, as a lookahead of the given number of
records (the records are read with the lenient checks of a lookahead and
all changes are undone afterwards). The condition is then evaluated with
the loop variable of the current iteration, so that it can refer to the
variables of the current record (``KA[k]``) and of the next one
(``KA[k+1]``). The loop ends if the condition is true, or if one of its
variables is not available, e.g. ``KA[k+1]`` when there is no next
record of this kind. When writing, there is no record to read ahead: the
condition is evaluated with the variables of the dictionary, and a
missing ``KA[k+1]`` after the last element again ends the loop. In this
way, each block of records gets its own counter starting at 1, although
the number of records of a block is not given anywhere (the GENDF
flavor uses this for the production records and the matrix records of a
section, see :doc:`GENDF files <gendf_files>`).

A loop within the lookahead of an ``if`` statement ends when the records
of the lookahead have been read. When writing, the C++ parser evaluates
the condition of an ``if`` with a lookahead with a negative default
value for an element of an array that is absent from the dictionary;
such a condition should therefore not be satisfied by a negative value,
e.g. ``KB[1] > 0`` rather than ``KB[1] != 0`` (the Python parser
treats a comparison with a missing variable as false).
