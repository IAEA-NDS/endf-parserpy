#ifndef INDEX_SHIFTER_HPP
#define INDEX_SHIFTER_HPP


#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <pybind11/numpy.h>
#include <map>
#include <string>
#include <vector>
#include <climits>
#include <cmath>
#include <cstring>


namespace py = pybind11;


// Paths executed rarely from the generated write functions (the
// registration of elements in list mode, the first use of an accessor)
// are kept out of line, so that these large functions only contain a
// test and a call for them. The speed of the frequently executed parts of
// a write function was found to depend on the code inlined for such
// paths even where they are not executed (e.g. writing decay data in
// dict mode up to 5% slower after a registration was removed from a
// loop that is not executed for these data).
#if defined(__GNUC__) || defined(__clang__)
#define INDEX_SHIFTER_NOINLINE __attribute__((noinline))
#elif defined(_MSC_VER)
#define INDEX_SHIFTER_NOINLINE __declspec(noinline)
#else
#define INDEX_SHIFTER_NOINLINE
#endif


// Fast item access for exact Python dict/list objects. In all other cases
// (missing key, index out of range, subclasses which may override
// __getitem__ or __missing__) the generic accessor is used, so that the
// behavior including the raised Python exceptions remains the same.
inline py::object index_shifter_get_item(const py::dict& obj, int key) {
    if (PyDict_CheckExact(obj.ptr())) {
        PyObject* pykey = PyLong_FromLong(key);
        if (pykey == nullptr) throw py::error_already_set();
        PyObject* item = PyDict_GetItemWithError(obj.ptr(), pykey);
        Py_DECREF(pykey);
        if (item != nullptr) return py::reinterpret_borrow<py::object>(item);
        if (PyErr_Occurred()) throw py::error_already_set();
    }
    return obj[py::cast(key)];
}

inline py::object index_shifter_get_item(const py::list& obj, int key) {
    if (PyList_CheckExact(obj.ptr()) && key >= 0 && key < PyList_GET_SIZE(obj.ptr())) {
        return py::reinterpret_borrow<py::object>(PyList_GET_ITEM(obj.ptr(), key));
    }
    return obj[py::cast(key)];
}

inline py::object index_shifter_get_item(const py::dict& obj, const py::str& key) {
    if (PyDict_CheckExact(obj.ptr())) {
        PyObject* item = PyDict_GetItemWithError(obj.ptr(), key.ptr());
        if (item != nullptr) return py::reinterpret_borrow<py::object>(item);
        if (PyErr_Occurred()) throw py::error_already_set();
    }
    return obj[key];
}

// In list mode, an array may also be given as an object other than a list
// that supports the buffer protocol, in particular a numpy array as
// produced by parsing with array_type="numpy". Such an object is indexed
// directly. Converting it to a list with py::cast<py::list>, as done for
// other objects, gives the same elements, but converts the whole array on
// every access of an element.
inline bool index_shifter_is_buffer_array(const py::object& obj) {
    return ! PyList_Check(obj.ptr()) && PyObject_CheckBuffer(obj.ptr());
}

// Other sequences than lists (e.g. tuples, read-only views of lists) are
// indexed directly as well when values are only read. Converting them with
// py::cast<py::list> copied the whole sequence on every access of an
// element, which made writing take time quadratic in the length of the
// array. Mapping types, which also implement __getitem__, are excluded, as
// their conversion to a list (of the keys) differs from indexing. When
// default values have to be inserted, which is impossible for e.g. a
// tuple, the previous conversion (insertion into a temporary list) is kept.
inline bool index_shifter_is_other_sequence(const py::object& obj) {
    PyObject* p = obj.ptr();
    if (PyList_Check(p) || PyDict_Check(p) || ! PySequence_Check(p)) return false;
    if (PyTuple_Check(p)) return true;
    int has_keys = PyObject_HasAttrString(p, "keys");
    return has_keys == 0;
}

inline py::object index_shifter_get_item(const py::object& obj, int key) {
    return obj[py::cast(key)];
}


// Fast reading of the elements of numpy arrays. Only objects of the exact
// type numpy.ndarray are read directly from memory, not subclasses, whose
// indexing may differ (e.g. numpy.matrix or masked arrays), and only arrays
// whose dtype is one of numpy's builtin descriptors (native byte order) of
// float64, float32 and the integer types. The type is first recognized by
// its name, so that numpy is never imported here for other objects. Data,
// shape and strides are read from the array object (public fields of
// PyArrayObject); no Python code runs in between.

enum CppNdarrayKind {
    NDKIND_NONE = 0, NDKIND_FLOAT64, NDKIND_FLOAT32, NDKIND_SIGNED, NDKIND_UNSIGNED
};

struct CppNdarrayView {
    const char* data;
    int ndim;
    const Py_intptr_t* dims;
    const Py_intptr_t* strides;
    int kind;
    int itemsize;
};

class CppNdarrayTypes {
public:
    PyTypeObject* type;

    static CppNdarrayTypes& get() {
        // allocated once and never destroyed (the descriptors are kept)
        static CppNdarrayTypes* inst = new CppNdarrayTypes();
        return *inst;
    }

    bool find(PyObject* descr, int& kind, int& itemsize) const {
        for (int i = 0; i < num; i++) {
            if (entries[i].descr == descr) {
                kind = entries[i].kind;
                itemsize = entries[i].itemsize;
                return true;
            }
        }
        return false;
    }

private:
    struct Entry { PyObject* descr; int kind; int itemsize; };
    Entry entries[12];
    int num;

    void add(py::detail::npy_api& api, int typenum, int kind, int itemsize) {
        PyObject* descr = api.PyArray_DescrFromType_(typenum);
        if (descr == nullptr) throw py::error_already_set();
        entries[num].descr = descr;  // reference kept
        entries[num].kind = kind;
        entries[num].itemsize = itemsize;
        num++;
    }

    CppNdarrayTypes() : num(0) {
        typedef py::detail::npy_api api_t;
        api_t& api = api_t::get();
        type = api.PyArray_Type_;
        add(api, api_t::NPY_DOUBLE_, NDKIND_FLOAT64, sizeof(double));
        add(api, api_t::NPY_FLOAT_, NDKIND_FLOAT32, sizeof(float));
        add(api, api_t::NPY_BYTE_, NDKIND_SIGNED, sizeof(signed char));
        add(api, api_t::NPY_UBYTE_, NDKIND_UNSIGNED, sizeof(unsigned char));
        add(api, api_t::NPY_SHORT_, NDKIND_SIGNED, sizeof(short));
        add(api, api_t::NPY_USHORT_, NDKIND_UNSIGNED, sizeof(unsigned short));
        add(api, api_t::NPY_INT_, NDKIND_SIGNED, sizeof(int));
        add(api, api_t::NPY_UINT_, NDKIND_UNSIGNED, sizeof(unsigned int));
        add(api, api_t::NPY_LONG_, NDKIND_SIGNED, sizeof(long));
        add(api, api_t::NPY_ULONG_, NDKIND_UNSIGNED, sizeof(unsigned long));
        add(api, api_t::NPY_LONGLONG_, NDKIND_SIGNED, sizeof(long long));
        add(api, api_t::NPY_ULONGLONG_, NDKIND_UNSIGNED, sizeof(unsigned long long));
    }
};

// whether obj is a numpy array readable by the fast path; fills view
inline bool cpp_ndarray_view(PyObject* obj, CppNdarrayView& view) {
    static PyTypeObject* ndarray_type = nullptr;
    PyTypeObject* tp = Py_TYPE(obj);
    if (tp != ndarray_type) {
        if (ndarray_type != nullptr || std::strcmp(tp->tp_name, "numpy.ndarray") != 0) {
            return false;
        }
        if (tp != CppNdarrayTypes::get().type) return false;
        ndarray_type = tp;
    }
    const py::detail::PyArray_Proxy* arr = py::detail::array_proxy(obj);
    if (! CppNdarrayTypes::get().find(arr->descr, view.kind, view.itemsize)) return false;
    view.data = arr->data;
    view.ndim = arr->nd;
    view.dims = reinterpret_cast<const Py_intptr_t*>(arr->dimensions);
    view.strides = reinterpret_cast<const Py_intptr_t*>(arr->strides);
    return true;
}

inline long long cpp_ndarray_read_signed(const char* ptr, int size) {
    switch (size) {
        case 1: { signed char v; std::memcpy(&v, ptr, 1); return v; }
        case 2: { short v; std::memcpy(&v, ptr, 2); return v; }
        case 4: { int v; std::memcpy(&v, ptr, 4); return v; }
        default: { long long v; std::memcpy(&v, ptr, 8); return v; }
    }
}

inline unsigned long long cpp_ndarray_read_unsigned(const char* ptr, int size) {
    switch (size) {
        case 1: { unsigned char v; std::memcpy(&v, ptr, 1); return v; }
        case 2: { unsigned short v; std::memcpy(&v, ptr, 2); return v; }
        case 4: { unsigned int v; std::memcpy(&v, ptr, 4); return v; }
        default: { unsigned long long v; std::memcpy(&v, ptr, 8); return v; }
    }
}

// Python float or int with the value of the element at ptr, which is
// converted in the same way as the numpy scalar obtained by indexing; an
// empty object for float32 (a numpy.float32 is converted differently than
// a Python float in integer fields) and for integers outside the range of
// int (so that the error is the same), for which the generic access is used
inline py::object cpp_ndarray_element(const CppNdarrayView& view, const char* ptr) {
    PyObject* res = nullptr;
    switch (view.kind) {
        case NDKIND_FLOAT64: {
            double v;
            std::memcpy(&v, ptr, sizeof(double));
            res = PyFloat_FromDouble(v);
            break;
        }
        case NDKIND_SIGNED: {
            long long v = cpp_ndarray_read_signed(ptr, view.itemsize);
            if (v < INT_MIN || v > INT_MAX) return py::object();
            res = PyLong_FromLongLong(v);
            break;
        }
        case NDKIND_UNSIGNED: {
            unsigned long long v = cpp_ndarray_read_unsigned(ptr, view.itemsize);
            if (v > static_cast<unsigned long long>(INT_MAX)) return py::object();
            res = PyLong_FromLongLong(static_cast<long long>(v));
            break;
        }
        default:
            return py::object();
    }
    if (res == nullptr) throw py::error_already_set();
    return py::reinterpret_steal<py::object>(res);
}

// element i of a one-dimensional numpy array, or an empty object if the
// generic access is to be used (also for an index out of range)
inline py::object cpp_ndarray_get_item(const py::object& obj, int i) {
    CppNdarrayView view;
    if (! cpp_ndarray_view(obj.ptr(), view) || view.ndim != 1 || i < 0 || i >= view.dims[0]) {
        return py::object();
    }
    return cpp_ndarray_element(view, view.data + i * view.strides[0]);
}

// Conversion of a TAB1/TAB2 table to std::vector<EndfFloatCpp> or
// std::vector<int>, equivalent to py::cast<V>(obj), filling the vector in
// a single loop from a one-dimensional numpy array readable by the fast
// path (for floats also of float32, as the target type is known; for
// integers only of an integer type and with all values in the range of
// int)
inline bool cpp_ndarray_to_vector(const CppNdarrayView& view, std::vector<EndfFloatCpp>& vec) {
    const Py_intptr_t n = view.dims[0];
    vec.reserve(n);
    for (Py_intptr_t i = 0; i < n; i++) {
        const char* ptr = view.data + i * view.strides[0];
        double v;
        switch (view.kind) {
            case NDKIND_FLOAT64: std::memcpy(&v, ptr, sizeof(double)); break;
            case NDKIND_FLOAT32: { float f; std::memcpy(&f, ptr, sizeof(float)); v = f; break; }
            case NDKIND_SIGNED: v = static_cast<double>(cpp_ndarray_read_signed(ptr, view.itemsize)); break;
            case NDKIND_UNSIGNED: v = static_cast<double>(cpp_ndarray_read_unsigned(ptr, view.itemsize)); break;
            default: return false;
        }
        vec.push_back(EndfFloatCpp(v));
    }
    return true;
}

inline bool cpp_ndarray_to_vector(const CppNdarrayView& view, std::vector<int>& vec) {
    if (view.kind != NDKIND_SIGNED && view.kind != NDKIND_UNSIGNED) return false;
    const Py_intptr_t n = view.dims[0];
    vec.reserve(n);
    for (Py_intptr_t i = 0; i < n; i++) {
        const char* ptr = view.data + i * view.strides[0];
        if (view.kind == NDKIND_SIGNED) {
            long long v = cpp_ndarray_read_signed(ptr, view.itemsize);
            if (v < INT_MIN || v > INT_MAX) return false;
            vec.push_back(static_cast<int>(v));
        } else {
            unsigned long long v = cpp_ndarray_read_unsigned(ptr, view.itemsize);
            if (v > static_cast<unsigned long long>(INT_MAX)) return false;
            vec.push_back(static_cast<int>(v));
        }
    }
    return true;
}

// The value of an integer field of the data to write, as py::cast<int>
// except for a number that is not an integer: a float with an integral
// value (e.g. 5.0, also a numpy float or another object with __float__
// but without __index__, e.g. an EndfFloat object) is the integer, as
// in EndfParserPy (without strict_datatypes); another float raises a
// ValueError, and an object that is not a number (e.g. a string or None)
// a TypeError, naming the variable instead of the error of the cast
// ("Unable to cast Python instance of type <class 'float'> to C++ type").
INDEX_SHIFTER_NOINLINE inline int cpp_cast_int_other(PyObject* p, const char* varname) {
    std::string what = std::string("the variable `") + varname
        + "` of an integer field must be an integer";
    if (! PyFloat_Check(p) && PyIndex_Check(p)) {
        // an int subclass (e.g. bool) or a numpy integer
        try {
            return py::cast<int>(py::handle(p));
        } catch (const py::cast_error&) {
            throw py::value_error(what + " in the range of a C++ int, but is "
                + py::repr(py::handle(p)).cast<std::string>());
        }
    }
    PyNumberMethods* nb = Py_TYPE(p)->tp_as_number;
    if (PyFloat_Check(p) || (nb != nullptr && nb->nb_float != nullptr)) {
        double d = PyFloat_AsDouble(p);
        if (d == -1.0 && PyErr_Occurred()) throw py::error_already_set();
        if (std::isfinite(d) && d == std::floor(d) && d >= INT_MIN && d <= INT_MAX) {
            return static_cast<int>(d);
        }
        throw py::value_error(what + ", but is "
            + py::repr(py::handle(p)).cast<std::string>()
            + " (a float is accepted if its value is an integer)");
    }
    throw py::type_error(what + ", but is of type `" + Py_TYPE(p)->tp_name
        + "`: " + py::repr(py::handle(p)).cast<std::string>());
}

inline int cpp_cast_int(const py::handle& h, const char* varname) {
    PyObject* p = h.ptr();
    if (PyLong_CheckExact(p)) {
        int overflow;
        long v = PyLong_AsLongAndOverflow(p, &overflow);
        if (overflow == 0 && v >= INT_MIN && v <= INT_MAX && ! (v == -1 && PyErr_Occurred())) {
            return static_cast<int>(v);
        }
        if (PyErr_Occurred()) PyErr_Clear();
    }
    return cpp_cast_int_other(p, varname);
}

template <typename V>
inline V cpp_cast_vector(const py::object& obj) {
    CppNdarrayView view;
    if (cpp_ndarray_view(obj.ptr(), view) && view.ndim == 1) {
        V vec;
        if (cpp_ndarray_to_vector(view, vec)) return vec;
    }
    return py::cast<V>(obj);
}

// A list of integers (NBT and INT of a TAB1/TAB2 table) as by
// cpp_cast_vector<std::vector<int>>, with the conversion of each element
// of a sequence by cpp_cast_int if the cast fails (e.g. for a float),
// whose error names the variable.
inline std::vector<int> cpp_cast_int_vector(const py::object& obj, const char* varname) {
    try {
        return cpp_cast_vector<std::vector<int>>(obj);
    } catch (const py::cast_error&) {
        if (! PySequence_Check(obj.ptr()) || PyUnicode_Check(obj.ptr())) {
            throw py::type_error(std::string("the variable `") + varname
                + "` must be a sequence of integers, but is of type `"
                + Py_TYPE(obj.ptr())->tp_name + "`");
        }
    }
    std::vector<int> vec;
    py::sequence seq = py::reinterpret_borrow<py::sequence>(obj);
    vec.reserve(seq.size());
    for (auto item : seq) vec.push_back(cpp_cast_int(item, varname));
    return vec;
}

// equivalent of py::cast<V>(obj) without overhead if obj is already of type V
template <typename V>
inline V index_shifter_as(const py::object& obj);

// An array in dict mode that is not a dict. An array in the list form (a
// list, a tuple or a numpy array), e.g. of data parsed with array_type
// "list" or "numpy" and written without this option, raises a ValueError
// naming the option, instead of the error of the conversion of the list to
// a dict ("dictionary update sequence element #0 has length 66; 2 is
// required"). Another mapping is converted. Not inlined: only reached for
// an array that is not a dict, so that the access of a dict is unchanged.
INDEX_SHIFTER_NOINLINE inline py::dict index_shifter_dict_from_other(const py::object& obj) {
    PyObject* p = obj.ptr();
    if (PyList_Check(p) || PyTuple_Check(p) || index_shifter_is_buffer_array(obj)) {
        throw py::value_error(
            std::string("an array of the data to write is a `") + Py_TYPE(p)->tp_name
            + "`, but writing with array_type \"dict\" (the default) expects a "
            "dict for each array: data parsed with array_type \"list\" or "
            "\"numpy\" must be written with the same array_type, e.g. with "
            "write_opts={\"array_type\": \"numpy\"} for the functions of the "
            "module or with EndfParserCpp(array_type=\"numpy\")");
    }
    return py::cast<py::dict>(obj);
}

template <>
inline py::dict index_shifter_as<py::dict>(const py::object& obj) {
    if (PyDict_Check(obj.ptr())) return py::reinterpret_borrow<py::dict>(obj);
    return index_shifter_dict_from_other(obj);
}

template <>
inline py::list index_shifter_as<py::list>(const py::object& obj) {
    if (PyList_Check(obj.ptr())) return py::reinterpret_borrow<py::list>(obj);
    return py::cast<py::list>(obj);
}


template <int N>
class CppArrayAccessor;


class IndexShifter {

    template <int N>
    friend class CppArrayAccessor;

private:
    int start_index;
    bool accessed;
    bool list_mode;
    std::vector<IndexShifter> next_level;

    // index bookkeeping of the next level for the element at position idx
    // (relative to the first index accessed at this level); elements may be
    // skipped, e.g. inner arrays without elements, and with dict arrays an
    // element may precede the first one accessed (list mode rejects negative
    // positions in shift_index)
    IndexShifter& get_next_level(int idx) {
        if (idx < 0) {
            next_level.insert(next_level.begin(), -idx, IndexShifter(list_mode));
            start_index += idx;
            idx = 0;
        } else if (idx >= static_cast<int>(next_level.size())) {
            next_level.resize(idx + 1, IndexShifter(list_mode));
        }
        return next_level[idx];
    }

    // element access, for numpy arrays with the fast path
    py::object get_item(const py::list& obj, int key) {
        return index_shifter_get_item(obj, key);
    }

    py::object get_item(const py::dict& obj, int key) {
        return index_shifter_get_item(obj, key);
    }

    py::object get_item(const py::object& obj, int key) {
        py::object item = cpp_ndarray_get_item(obj, key);
        if (item) return item;
        return index_shifter_get_item(obj, key);
    }

    // element (key, recipe_indices[i+1], ...) of a numpy array with one
    // dimension per remaining index (at least two), e.g. a regular block
    // of trailing indices, with the index bookkeeping of the next levels
    // as in the recursion; an empty object if the generic access is to be
    // used
    py::object get_item_nd(const py::list&, IndexShifter&, int, const std::vector<int>&, int) {
        return py::object();
    }

    py::object get_item_nd(const py::dict&, IndexShifter&, int, const std::vector<int>&, int) {
        return py::object();
    }

    py::object get_item_nd(
        const py::object& obj, IndexShifter& next, int key, const std::vector<int>& recipe_indices, int i
    ) {
        CppNdarrayView view;
        const int ndim = static_cast<int>(recipe_indices.size()) - i;
        if (ndim < 2 || ! cpp_ndarray_view(obj.ptr(), view) || view.ndim != ndim
            || key < 0 || key >= view.dims[0]) {
            return py::object();
        }
        const char* ptr = view.data + key * view.strides[0];
        IndexShifter* level = &next;
        for (int d = 1; d < ndim; d++) {
            int index_value;
            int pos = level->shift_index(recipe_indices[i+d], index_value);
            if (pos < 0 || pos >= view.dims[d]) return py::object();
            ptr += pos * view.strides[d];
            // get_next_level only changes the levels below `level`
            if (d + 1 < ndim) level = &level->get_next_level(index_value);
        }
        return cpp_ndarray_element(view, ptr);
    }

    // position in the Python container of the element with the recipe
    // index py_index_value (index_value: position relative to the first
    // recipe index accessed at this level)
    int shift_index(int py_index_value, int& index_value) {
        if (!accessed) {
            accessed = true;
            start_index = py_index_value;
        }
        index_value = py_index_value - start_index;
        if (list_mode) {
            py_index_value = index_value;
            if (py_index_value < 0) {
                throw std::out_of_range("list index out of range");
            }
        }
        return py_index_value;
    }

    bool key_exists(const py::list& obj, int key) {
        return key < obj.size();
    }

    bool key_exists(const py::object& obj, int key) {
        return key < py::len(obj);
    }

    bool key_exists(const py::dict& obj, int key) {
        return obj.contains(py::cast(key));
    }

    void insert_obj(py::list pyobj, int key, py::object elem) {
        if (key == pyobj.size()) {
            pyobj.append(elem);
        } else {
            pyobj[key] = elem;
        }
    }

    void insert_obj(py::dict pyobj, int key, py::object elem) {
        pyobj[py::cast(key)] = elem;
    }

    void insert_obj(py::object pyobj, int key, py::object elem) {
        if (key == py::len(pyobj)) {
            pyobj.attr("append")(elem);
        } else {
            pyobj[py::cast(key)] = elem;
        }
    }

    // empty container for a missing element of pyobj
    static py::object new_container(const py::list&) { return py::list(); }
    static py::object new_container(const py::dict&) { return py::dict(); }
    static py::object new_container(const py::object&) { return py::list(); }

    py::object setdefault_any(
        const py::object& pyobj, const std::vector<int>& recipe_indices, const py::object& defval, int i
    ) {
        if (list_mode) {
            if (index_shifter_is_buffer_array(pyobj)
                || (defval.is_none() && index_shifter_is_other_sequence(pyobj))) {
                return setdefault_i(pyobj, recipe_indices, defval, i);
            }
            return setdefault_i(index_shifter_as<py::list>(pyobj), recipe_indices, defval, i);
        } else {
            return setdefault_i(index_shifter_as<py::dict>(pyobj), recipe_indices, defval, i);
        }
    }

    template <typename V>
    py::object setdefault_i(
        const V& pyobj, const std::vector<int>& recipe_indices, const py::object& defval, int i
    ) {
        int index_value;
        int py_index_value = shift_index(recipe_indices[i], index_value);
        bool has_defval = ! defval.is_none();
        if (i+1 < recipe_indices.size()) {
            auto& next_level = get_next_level(index_value);
            if (has_defval && ! key_exists(pyobj, py_index_value)) {
                insert_obj(pyobj, py_index_value, new_container(pyobj));
            }
            if (! has_defval) {
                py::object item = get_item_nd(pyobj, next_level, py_index_value, recipe_indices, i);
                if (item) return item;
            }
            return next_level.setdefault_any(
                index_shifter_get_item(pyobj, py_index_value),
                recipe_indices, defval, i+1
            );
        } else {
            if (has_defval && ! key_exists(pyobj, py_index_value)) {
                insert_obj(pyobj, py_index_value, defval);
            }
            if (has_defval) {
                return index_shifter_get_item(pyobj, py_index_value);
            }
            return get_item(pyobj, py_index_value);
        }
    }

public:
    // register the position of the element with the n given recipe
    // indices (one index per level, from the first) without accessing it,
    // so that the start index of each level is the first index of the loop
    // that creates the elements, also if an element remains empty
    void register_element(const int* recipe_indices, int n) {
        IndexShifter* level = this;
        for (int d = 0; d < n; d++) {
            int index_value;
            level->shift_index(recipe_indices[d], index_value);
            // get_next_level only changes the levels below `level`
            if (d + 1 < n) level = &level->get_next_level(index_value);
        }
    }

    IndexShifter()
        : start_index(0), accessed(false), list_mode(false) {}

    IndexShifter(bool list_mode)
        : start_index(0), accessed(false), list_mode(list_mode) {}

    py::object setdefault(const py::object& pyobj, const std::vector<int>& recipe_indices, const py::object& defval) {
        return setdefault_any(pyobj, recipe_indices, defval, 0);
    }

    py::object get_value(const py::object& pyobj, const std::vector<int>& recipe_indices) {
        return setdefault(pyobj, recipe_indices, py::none());
    }

};


class IndexShifterStore {

private:
    using IndexShifterMap = std::map<std::string, IndexShifter>;

    bool list_mode;
    py::dict refdict;
    IndexShifterMap index_shifter_map;

    py::object lookup(const std::string& varname, const py::str& key, const std::vector<int>& indices) {
        py::object pyobj = index_shifter_get_item(refdict, key);
        if (indices.empty()) {
            return pyobj;
        }
        IndexShifterMap::iterator it = index_shifter_map.find(varname);
        if (it == index_shifter_map.end()) {
            it = index_shifter_map.insert(std::make_pair(varname, IndexShifter(list_mode))).first;
        }
        return it->second.setdefault(pyobj, indices, py::none());
    }

public:
    IndexShifterStore()
        : list_mode(false) {}

    IndexShifterStore(py::dict refdict, bool list_mode)
        : refdict(refdict), list_mode(list_mode) {}

    py::object setdefault(const std::string& varname, const std::vector<int>& indices, const py::object& defval) {
        py::str key(varname);
        if (!defval.is_none() && !refdict.contains(key)) {
            if (indices.empty()) {
                refdict[key] = defval;
                return defval;
            } else if (list_mode) {
                refdict[key] = py::list();
            } else {
                refdict[key] = py::dict();
            }
        }
        if (defval.is_none()) {
            return lookup(varname, key, indices);
        }
        py::object pyobj = index_shifter_get_item(refdict, key);
        if (indices.empty()) {
            return pyobj;
        }
        IndexShifterMap::iterator it = index_shifter_map.find(varname);
        if (it == index_shifter_map.end()) {
            it = index_shifter_map.insert(std::make_pair(varname, IndexShifter(list_mode))).first;
        }
        return it->second.setdefault(pyobj, indices, defval);
    }

    // with list mode, register the element of a nested array with K
    // indices that the parsing code creates before the loop filling it
    // (see IndexShifter::register_element); dict arrays are indexed by the
    // recipe indices themselves. No std::string or std::vector is
    // constructed, so that a call costs nothing in dict mode.
    template <int K>
    void register_element(const char* varname, const int (&indices)[K]) {
        if (!list_mode) return;
        register_indices(varname, indices, K);
    }

    INDEX_SHIFTER_NOINLINE void register_indices(const char* varname, const int* indices, int n) {
        get_shifter(varname).register_element(indices, n);
    }

    // index bookkeeping of a variable, created if not yet present; the
    // reference remains valid as long as the store exists (element of a
    // std::map, from which no element is removed)
    IndexShifter& get_shifter(const char* varname) {
        std::string name(varname);
        IndexShifterMap::iterator it = index_shifter_map.find(name);
        if (it == index_shifter_map.end()) {
            it = index_shifter_map.insert(std::make_pair(name, IndexShifter(list_mode))).first;
        }
        return it->second;
    }

    bool is_list_mode() const {
        return list_mode;
    }

    // object of the variable in the dictionary and its index bookkeeping,
    // as retrieved by lookup (for CppArrayAccessor); false if the
    // dictionary is not an exact dict or does not contain the variable,
    // then the generic access is to be used (which raises the error)
    INDEX_SHIFTER_NOINLINE bool find_array(const char* varname, py::object& obj, IndexShifter*& shifter) {
        if (! PyDict_CheckExact(refdict.ptr())) return false;
        PyObject* item = PyDict_GetItemString(refdict.ptr(), varname);
        if (item == nullptr) return false;
        obj = py::reinterpret_borrow<py::object>(item);
        shifter = &get_shifter(varname);
        return true;
    }

    bool has_value(const std::string& varname) {
        return refdict.contains(varname);
    }

    // The value of a variable (no indices) or of an element of an array
    // for the condition of a lookahead statement evaluated with the
    // dictionary (writing): false if it is missing, which makes a
    // comparison with it false, as in EndfParserPy. The index
    // bookkeeping is that of get_value. Other errors are raised.
    bool find_value(const std::string& varname, const std::vector<int>& indices, py::object& value) {
        py::str key(varname);
        if (! refdict.contains(key)) return false;
        try {
            value = lookup(varname, key, indices);
        } catch (py::error_already_set& e) {
            if (e.matches(PyExc_KeyError) || e.matches(PyExc_IndexError)) return false;
            throw;
        } catch (const std::out_of_range&) {
            // a negative position in a list (see IndexShifter::shift_index)
            return false;
        }
        return true;
    }

    py::object get_value(const std::string& varname, const std::vector<int>& indices, const py::object& defval=py::none()) {
        py::str key(varname);
        if (! defval.is_none() && ! refdict.contains(key)) {
            return defval;
        }
        return lookup(varname, key, indices);
    }

};


// ---------------------------------------------------------------------
// Elements of an array variable in a loop (writing)
//
// get<T>({i1, ..., iN}) returns the element of the variable with N
// indices, equivalent to py::cast<T>(store.get_value(varname, {i1, ...}))
// for T = EndfFloatCpp or int, without the overhead of the generic access
// per element (std::string and std::vector arguments, lookup of the
// variable in the dictionary and of its index bookkeeping, creation of a
// Python object for an element of a numpy array). The accessor is
// declared before a loop and does nothing before its first use, so that
// a loop without iterations behaves as before. On each use, the index
// bookkeeping of the IndexShifter of the variable is updated level by
// level as by the generic access; only the containers of the levels are
// kept for the next use, which is valid as the dictionary is not modified
// while writing. Exact dicts (dict mode), exact lists and numpy arrays
// readable by the fast path (list mode) are indexed directly. An element
// of a list or dict that is not an exact float (or exact int for
// T = int), e.g. an EndfFloat object with its original string, is
// converted with py::cast<T> as by the generic access. In all other cases
// (other containers, missing elements, numpy elements requiring a numpy
// scalar or not convertible to T) the generic access is used for the
// element, which leads to the same result or exception: it repeats the
// steps of the index bookkeeping already done, which have no effect the
// second time.
// ---------------------------------------------------------------------

inline std::vector<int> cpp_intg_row_values(const py::object& row, int n);

template <int N>
class CppArrayAccessor {

public:
    CppArrayAccessor(IndexShifterStore& store, const char* varname)
        : store(store), varname(varname), shifter(nullptr), num_levels(0) {}

    template <typename T>
    T get(const int (&indices)[N]) {
        T value;
        if (! get_fast(indices, value)) {
            convert_generic(store.get_value(
                varname, std::vector<int>(indices, indices + N), py::none()), value);
        }
        return value;
    }

    // The first n values of the row of integers of an INTG record, the
    // element of the variable with N indices, equivalent to
    // cpp_intg_row_values(store.get_value(varname, {i1, ...}), n). A row
    // in a list or dict is read by cpp_intg_row_values; a row of a numpy
    // array with one dimension more than indices (e.g. the values KIJ of
    // the INTG records of a loop, one row per record) is read directly
    // from memory, without the creation of a numpy array for the row.
    std::vector<int> get_int_row(const int (&indices)[N], int n) {
        std::vector<int> vals;
        if (get_int_row_fast(indices, n, vals)) {
            return vals;
        }
        return cpp_intg_row_values(store.get_value(
            varname, std::vector<int>(indices, indices + N), py::none()), n);
    }

private:
    enum Kind { KIND_OTHER, KIND_DICT, KIND_LIST, KIND_NDARRAY };

    IndexShifterStore& store;
    const char* varname;
    // index bookkeeping of the variable (element of a std::map, so the
    // pointer remains valid); nullptr before the first use
    IndexShifter* shifter;
    // containers of the levels 0 to num_levels-1 (level 0: the variable),
    // each one with the position in the container of the level above
    int num_levels;
    py::object cont[N];
    int kind[N];
    int pos_above[N];
    CppNdarrayView view[N];

    void set_level(int d, PyObject* obj, int pos) {
        cont[d] = py::reinterpret_borrow<py::object>(obj);
        pos_above[d] = pos;
        if (store.is_list_mode()) {
            if (PyList_CheckExact(obj)) {
                kind[d] = KIND_LIST;
            } else if (cpp_ndarray_view(obj, view[d])) {
                kind[d] = KIND_NDARRAY;
            } else {
                kind[d] = KIND_OTHER;
            }
        } else {
            kind[d] = PyDict_CheckExact(obj) ? KIND_DICT : KIND_OTHER;
        }
        num_levels = d + 1;
    }

    // element at position pos of the container of level d (borrowed
    // reference), nullptr if missing
    PyObject* get_item(int d, int pos) {
        PyObject* obj = cont[d].ptr();
        if (kind[d] == KIND_LIST) {
            if (pos < 0 || pos >= PyList_GET_SIZE(obj)) return nullptr;
            return PyList_GET_ITEM(obj, pos);
        }
        PyObject* key = PyLong_FromLong(pos);
        if (key == nullptr) throw py::error_already_set();
        PyObject* item = PyDict_GetItemWithError(obj, key);
        Py_DECREF(key);
        if (item == nullptr && PyErr_Occurred()) PyErr_Clear();
        return item;
    }

    void convert(PyObject* item, EndfFloatCpp& value) {
        if (PyFloat_CheckExact(item)) {
            value = EndfFloatCpp(PyFloat_AS_DOUBLE(item));
        } else {
            value = py::cast<EndfFloatCpp>(py::handle(item));
        }
    }

    // (an integer as by cpp_cast_int, whose error names the variable)
    void convert(PyObject* item, int& value) {
        value = cpp_cast_int(py::handle(item), varname);
    }

    // the conversion of the element of the generic access
    void convert_generic(const py::object& obj, EndfFloatCpp& value) {
        value = py::cast<EndfFloatCpp>(obj);
    }

    void convert_generic(const py::object& obj, int& value) {
        value = cpp_cast_int(obj, varname);
    }

    // integer element of a numpy array in the range of int
    static bool read_int(const CppNdarrayView& v, const char* ptr, int& value) {
        if (v.kind == NDKIND_SIGNED) {
            long long x = cpp_ndarray_read_signed(ptr, v.itemsize);
            if (x < INT_MIN || x > INT_MAX) return false;
            value = static_cast<int>(x);
            return true;
        }
        if (v.kind == NDKIND_UNSIGNED) {
            unsigned long long x = cpp_ndarray_read_unsigned(ptr, v.itemsize);
            if (x > static_cast<unsigned long long>(INT_MAX)) return false;
            value = static_cast<int>(x);
            return true;
        }
        return false;
    }

    // as the conversion of the Python float or int of cpp_ndarray_element
    static bool read_element(const CppNdarrayView& v, const char* ptr, EndfFloatCpp& value) {
        if (v.kind == NDKIND_FLOAT64) {
            double x;
            std::memcpy(&x, ptr, sizeof(double));
            value = EndfFloatCpp(x);
            return true;
        }
        int x;
        if (! read_int(v, ptr, x)) return false;
        value = EndfFloatCpp(static_cast<double>(x));
        return true;
    }

    static bool read_element(const CppNdarrayView& v, const char* ptr, int& value) {
        return read_int(v, ptr, value);
    }

    // element of a numpy array of level d with one dimension per remaining
    // index, with the index bookkeeping of IndexShifter::setdefault_i and
    // IndexShifter::get_item_nd (pos and index_value: of level d)
    template <typename T>
    bool get_ndarray(
        int d, IndexShifter* level, int pos, int index_value, const int (&indices)[N], T& value
    ) {
        const CppNdarrayView& v = view[d];
        const int ndim = N - d;
        if (v.ndim != ndim) return false;
        if (ndim > 1) level = &level->get_next_level(index_value);
        if (pos < 0 || pos >= v.dims[0]) return false;
        const char* ptr = v.data + pos * v.strides[0];
        for (int e = 1; e < ndim; e++) {
            int iv;
            int p = level->shift_index(indices[d+e], iv);
            if (p < 0 || p >= v.dims[e]) return false;
            ptr += p * v.strides[e];
            if (e + 1 < ndim) level = &level->get_next_level(iv);
        }
        return read_element(v, ptr, value);
    }

    // the row of a numpy array of level d with one dimension per
    // remaining index and one for the values, with the index bookkeeping
    // of get_ndarray
    bool get_ndarray_row(
        int d, IndexShifter* level, int pos, int index_value, const int (&indices)[N],
        int n, std::vector<int>& vals
    ) {
        const CppNdarrayView& v = view[d];
        const int ndim = N - d;
        if (v.ndim != ndim + 1) return false;
        if (v.kind != NDKIND_SIGNED && v.kind != NDKIND_UNSIGNED) return false;
        if (ndim > 1) level = &level->get_next_level(index_value);
        if (pos < 0 || pos >= v.dims[0]) return false;
        const char* ptr = v.data + pos * v.strides[0];
        for (int e = 1; e < ndim; e++) {
            int iv;
            int p = level->shift_index(indices[d+e], iv);
            if (p < 0 || p >= v.dims[e]) return false;
            ptr += p * v.strides[e];
            if (e + 1 < ndim) level = &level->get_next_level(iv);
        }
        if (v.dims[ndim] < n) return false;
        vals.reserve(n);
        for (int i = 0; i < n; i++) {
            int x;
            if (! read_int(v, ptr + i * v.strides[ndim], x)) return false;
            vals.push_back(x);
        }
        return true;
    }

    // the levels as in get_fast, the row as in get_int_row
    bool get_int_row_fast(const int (&indices)[N], int n, std::vector<int>& vals) {
        if (shifter == nullptr) {
            py::object obj;
            IndexShifter* sh;
            if (! store.find_array(varname, obj, sh)) return false;
            set_level(0, obj.ptr(), 0);
            shifter = sh;
        }
        IndexShifter* level = shifter;
        for (int d = 0; d < N; d++) {
            if (kind[d] == KIND_OTHER) return false;
            int index_value;
            int pos = level->shift_index(indices[d], index_value);
            if (kind[d] == KIND_NDARRAY) {
                return get_ndarray_row(d, level, pos, index_value, indices, n, vals);
            }
            if (d + 1 == N) {
                PyObject* item = get_item(d, pos);
                if (item == nullptr) return false;
                vals = cpp_intg_row_values(py::reinterpret_borrow<py::object>(item), n);
                return true;
            }
            // get_next_level only changes the levels below `level`
            level = &level->get_next_level(index_value);
            if (num_levels <= d + 1 || pos_above[d+1] != pos) {
                PyObject* item = get_item(d, pos);
                if (item == nullptr) return false;
                set_level(d + 1, item, pos);
            }
        }
        return false;
    }

    template <typename T>
    bool get_fast(const int (&indices)[N], T& value) {
        if (shifter == nullptr) {
            py::object obj;
            IndexShifter* sh;
            if (! store.find_array(varname, obj, sh)) return false;
            set_level(0, obj.ptr(), 0);
            shifter = sh;
        }
        IndexShifter* level = shifter;
        for (int d = 0; d < N; d++) {
            if (kind[d] == KIND_OTHER) return false;
            int index_value;
            int pos = level->shift_index(indices[d], index_value);
            if (kind[d] == KIND_NDARRAY) {
                return get_ndarray(d, level, pos, index_value, indices, value);
            }
            if (d + 1 == N) {
                PyObject* item = get_item(d, pos);
                if (item == nullptr) return false;
                convert(item, value);
                return true;
            }
            // get_next_level only changes the levels below `level`
            level = &level->get_next_level(index_value);
            if (num_levels <= d + 1 || pos_above[d+1] != pos) {
                PyObject* item = get_item(d, pos);
                if (item == nullptr) return false;
                set_level(d + 1, item, pos);
            }
        }
        return false;
    }

};


// ---------------------------------------------------------------------
// Registration of elements of a nested array in a loop (writing)
//
// register_element<K>({i1, ..., iK}) is equivalent to
// store.register_element<K>(varname, {i1, ..., iK}), but the index
// bookkeeping of the variable is looked up in the store only at the first
// registration in list mode, not at every one. The registrar is declared
// before a loop and does nothing before its first use. The pointer remains
// valid while the store exists (see IndexShifterStore::get_shifter); the
// registrar is declared in the scope of the store.
// ---------------------------------------------------------------------

class CppElementRegistrar {

public:
    CppElementRegistrar(IndexShifterStore& store, const char* varname)
        : store(store), varname(varname), shifter(nullptr) {}

    template <int K>
    void register_element(const int (&indices)[K]) {
        if (! store.is_list_mode()) return;
        register_indices(indices, K);
    }

private:
    INDEX_SHIFTER_NOINLINE void register_indices(const int* indices, int n) {
        if (shifter == nullptr) shifter = &store.get_shifter(varname);
        shifter->register_element(indices, n);
    }

    IndexShifterStore& store;
    const char* varname;
    IndexShifter* shifter;

};


// ---------------------------------------------------------------------
// Values of INTG records (writing)
//
// The first n elements of the row of integers of an INTG record, each one
// converted as py::cast<int>(row[py::cast(i)]), so that the row is
// retrieved from the dictionary once per record rather than once per
// field. Exact lists are read with PyList_GET_ITEM, one-dimensional numpy
// arrays of an integer type directly from memory. For other objects, a
// list or array with fewer than n elements, and a numpy array with values
// outside the range of int, the generic access is used for the remaining
// elements, so that the same exception is raised for the same element.
// ---------------------------------------------------------------------

inline std::vector<int> cpp_intg_row_values(const py::object& row, int n) {
    std::vector<int> vals;
    vals.reserve(n);
    PyObject* p = row.ptr();
    CppNdarrayView view;
    if (PyList_CheckExact(p)) {
        if (PyList_GET_SIZE(p) >= n) {
            for (int i = 0; i < n; i++) {
                vals.push_back(py::cast<int>(py::handle(PyList_GET_ITEM(p, i))));
            }
        }
    } else if (cpp_ndarray_view(p, view) && view.ndim == 1 && view.dims[0] >= n
               && (view.kind == NDKIND_SIGNED || view.kind == NDKIND_UNSIGNED)) {
        for (int i = 0; i < n; i++) {
            const char* ptr = view.data + i * view.strides[0];
            long long v;
            if (view.kind == NDKIND_SIGNED) {
                v = cpp_ndarray_read_signed(ptr, view.itemsize);
            } else {
                unsigned long long u = cpp_ndarray_read_unsigned(ptr, view.itemsize);
                if (u > static_cast<unsigned long long>(INT_MAX)) break;
                v = static_cast<long long>(u);
            }
            if (v < INT_MIN || v > INT_MAX) break;
            vals.push_back(static_cast<int>(v));
        }
    }
    for (int i = static_cast<int>(vals.size()); i < n; i++) {
        vals.push_back(py::cast<int>(row[py::cast(i)]));
    }
    return vals;
}


#endif // INDEX_SHIFTER_HPP
