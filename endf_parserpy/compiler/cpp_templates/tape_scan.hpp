#ifndef TAPE_SCAN_HPP
#define TAPE_SCAN_HPP

// When Python merges the various
// C++ files, there is no need
// to include them here
#ifndef PYTHON_COMPILE
#include <pybind11/pybind11.h>
#include <cstring>
#include <string>
#include <vector>
#endif

// The structural scan of an ENDF tape behind TapeIndex.from_file (see
// endf_parserpy/tape/index.py), as the function _tape_scan of the module
// with all flavors. It is the record-by-record scan of the Python
// function _scan in index.py over the records of a file, which are
// delimited by "\n" only (a record keeps a preceding "\r"), with the
// same classification of the records by their MAT/MF/MT control fields
// (columns 67-75), read as Python's int() reads them.
//
// The file is read through the method readinto of a binary file object
// into a buffer of chunk_bytes bytes; the partial last record of a chunk
// is moved to the front of the buffer and completed by the next read.
// The buffer only grows (doubling) for a record longer than itself, so
// the memory of the scan is bounded by about chunk_bytes plus the result.
//
// The scan does not raise the errors of the Python scan: where the
// Python scan raises a TapeStructureError (no records, no tape head, a
// material without its final MEND or TEND record), it returns None, and
// the caller runs the Python scan, which raises the error. A material
// with two sections with the same MF and MT numbers is returned with all
// its sections and a flag; the caller resolves it with the tape structure.

namespace cpp_tape_scan {

namespace py = pybind11;

struct section_record {
  int mf;
  int mt;
  long long offset;
  long long length;
  long long line_count;
};

struct material_record {
  int mat;
  // the first 22 bytes of the first record (the C1 and C2 fields of the
  // HEAD record, ZA and AWR), read by the caller
  std::string head;
  long long offset;
  long long length;
  size_t first_section;
  size_t num_sections;
  bool repeated;
};

// the ASCII whitespace that int() and bytes.strip() of Python remove
inline bool is_space(unsigned char c) {
  return c == ' ' || (c >= '\t' && c <= '\r');
}

inline bool is_blank(const char* p, size_t n) {
  for (size_t i = 0; i < n; i++) {
    if (! is_space(static_cast<unsigned char>(p[i]))) {
      return false;
    }
  }
  return true;
}

// int() of Python for the bytes [p, p + n) of a control field, and 0
// where int() raises a ValueError (see _control_int in records.py): ASCII
// whitespace around an optional sign and decimal digits, which may be
// separated by single underscores
inline int control_int(const char* p, size_t n) {
  size_t b = 0;
  size_t e = n;
  while (b < e && is_space(static_cast<unsigned char>(p[b]))) b++;
  while (e > b && is_space(static_cast<unsigned char>(p[e - 1]))) e--;
  if (b == e) {
    return 0;
  }
  bool negative = false;
  if (p[b] == '+' || p[b] == '-') {
    negative = p[b] == '-';
    b++;
  }
  if (b == e || p[b] < '0' || p[b] > '9') {
    return 0;
  }
  long value = 0;
  bool underscore = false;
  for (size_t i = b; i < e; i++) {
    char c = p[i];
    if (c >= '0' && c <= '9') {
      // the fields have at most four columns
      value = value * 10 + (c - '0');
      underscore = false;
    } else if (c == '_' && ! underscore) {
      underscore = true;
    } else {
      return 0;
    }
  }
  if (underscore) {
    return 0;
  }
  return static_cast<int>(negative ? -value : value);
}

// the bytes [a, b) of the field of n bytes at p, as a Python slice
inline int control_slice(const char* p, size_t n, size_t a, size_t b) {
  if (n <= a) {
    return 0;
  }
  return control_int(p + a, (b < n ? b : n) - a);
}

class Scanner {
 public:
  explicit Scanner(bool ignore_missing_tpid)
    : ignore_missing_tpid_(ignore_missing_tpid), seen_(100 * 1000, 0) {}

  bool head_done = false;
  bool done = false;  // a TEND record has been seen
  bool handover = false;  // the Python scan raises an error
  bool has_tpid = false;
  std::string tpid;  // the tape head without "\n"
  long long tpid_offset = 0;
  long long tpid_length = 0;
  bool cur_open = false;
  std::vector<material_record> materials;
  std::vector<section_record> sections;

  // one record: the n bytes at part without "\n", at the offset of the
  // file, and its byte length with "\n" (n for an unterminated final
  // record)
  void record(const char* part, size_t n, long long offset, long long length) {
    if (! head_done) {
      if (! tape_head(part, n, offset, length)) {
        return;
      }
    }
    // the control field, part[66:75]
    const char* ctrl = part + 66;
    size_t ctrl_len = n > 66 ? (n - 66 < 9 ? n - 66 : 9) : 0;
    if (prev_valid_ && ctrl_len == prev_len_
        && std::memcmp(ctrl, prev_ctrl_, ctrl_len) == 0) {
      sec_length_ += length;
      sec_lines_ += 1;
      return;
    }
    if (is_blank(part, n)) {
      return;
    }
    int mat = control_slice(ctrl, ctrl_len, 0, 4);
    int mf = control_slice(ctrl, ctrl_len, 4, 6);
    int mt = control_slice(ctrl, ctrl_len, 6, 9);
    consume(mat, mf, mt, offset, length, part, n);
    // only a run of regular section records can be continued
    prev_valid_ = mat > 0 && mf > 0 && mt > 0;
    if (prev_valid_) {
      std::memcpy(prev_ctrl_, ctrl, ctrl_len);
      prev_len_ = ctrl_len;
    }
  }

  bool complete() const {
    return head_done && ! cur_open && ! handover;
  }

 private:
  bool ignore_missing_tpid_;
  bool sec_open_ = false;
  int sec_mf_ = 0;
  int sec_mt_ = 0;
  long long sec_offset_ = 0;
  long long sec_length_ = 0;
  long long sec_lines_ = 0;
  bool prev_valid_ = false;
  char prev_ctrl_[9];
  size_t prev_len_ = 0;
  material_record cur_;
  // the keys mf * 1000 + mt of the sections of the open material
  std::vector<unsigned char> seen_;
  std::vector<int> seen_keys_;

  // a record before the tape head (_scan_tpid): return whether it is to
  // be applied as a record of the material data
  bool tape_head(const char* part, size_t n, long long offset, long long length) {
    if (is_blank(part, n)) {
      return false;
    }
    int mat = control_slice(part, n, 66, 70);
    int mf = control_slice(part, n, 70, 72);
    int mt = control_slice(part, n, 72, 75);
    head_done = true;
    if (mat < 0 || mf != 0 || mt != 0) {
      if (! ignore_missing_tpid_) {
        handover = true;
        done = true;
        return false;
      }
      return true;
    }
    has_tpid = true;
    tpid.assign(part, n);
    tpid_offset = offset;
    tpid_length = length;
    return false;
  }

  void store_section(int mf, int mt, long long offset, long long length,
                     long long line_count) {
    int key = mf * 1000 + mt;
    if (seen_[key]) {
      cur_.repeated = true;
    } else {
      seen_[key] = 1;
      seen_keys_.push_back(key);
    }
    section_record sec = {mf, mt, offset, length, line_count};
    sections.push_back(sec);
  }

  void flush_section() {
    if (sec_open_ && cur_open) {
      store_section(sec_mf_, sec_mt_, sec_offset_, sec_length_, sec_lines_);
    }
    sec_open_ = false;
  }

  void close_material(long long end) {
    flush_section();
    cur_.length = end - cur_.offset;
    cur_.num_sections = sections.size() - cur_.first_section;
    materials.push_back(cur_);
    cur_open = false;
    for (size_t i = 0; i < seen_keys_.size(); i++) {
      seen_[seen_keys_[i]] = 0;
    }
    seen_keys_.clear();
  }

  // _consume_run of index.py for one record
  void consume(int mat, int mf, int mt, long long offset, long long length,
               const char* part, size_t n) {
    if (mat == -1) {  // TEND: end of tape
      done = true;
      return;
    }
    if (mat > 0 && mf > 0 && mt > 0) {  // a regular section record
      if (! cur_open) {
        cur_.mat = mat;
        cur_.head.assign(part, n < 22 ? n : 22);
        cur_.offset = offset;
        cur_.length = 0;
        cur_.first_section = sections.size();
        cur_.num_sections = 0;
        cur_.repeated = false;
        cur_open = true;
      }
      if (! sec_open_ || mf != sec_mf_ || mt != sec_mt_) {
        flush_section();
        sec_open_ = true;
        sec_mf_ = mf;
        sec_mt_ = mt;
        sec_offset_ = offset;
        sec_length_ = 0;
        sec_lines_ = 0;
      }
      sec_length_ += length;
      sec_lines_ += 1;
    } else if (mf != 0 && mt == 0) {  // SEND: end of section
      if (sec_open_ && cur_open) {
        store_section(sec_mf_, sec_mt_, sec_offset_, sec_length_ + length,
                      sec_lines_ + 1);
      }
      sec_open_ = false;
    } else if (mat == 0 && mf == 0 && mt == 0) {  // MEND: end of material
      flush_section();
      if (cur_open) {
        close_material(offset + length);
      }
    } else {  // FEND, or any other record
      flush_section();
    }
  }
};

// The scan of the file read by readinto (the bound method of a binary
// file object, positioned at the start of the file). Return None for the
// Python scan, or (tpid, materials): tpid is None or (record, offset,
// length), the record as bytes without "\n"; materials is a list of
// (MAT, head, offset, length, sections, repeated), head the first 22 bytes
// of the first record as bytes, sections a list of ((MF, MT), entry) in
// the order of the file, entry = section_entry(offset, length,
// line_count), and repeated whether two sections have the same MF and MT
// numbers.
inline py::object tape_scan(py::object readinto, long long chunk_bytes,
                            bool ignore_missing_tpid, py::object section_entry) {
  if (chunk_bytes < 1) {
    throw py::value_error("chunk_bytes must be positive");
  }
  Scanner scan(ignore_missing_tpid);
  std::vector<char> buf(static_cast<size_t>(chunk_bytes));
  size_t fill = 0;  // the bytes of buf that were read
  long long base = 0;  // the offset of buf[0] in the file
  while (! scan.done) {
    if (fill == buf.size()) {
      // a record longer than the buffer
      buf.resize(2 * buf.size());
    }
    py::memoryview view = py::memoryview::from_memory(
      buf.data() + fill, static_cast<py::ssize_t>(buf.size() - fill), false
    );
    py::object res = readinto(view);
    view.attr("release")();
    if (res.is_none()) {
      throw py::value_error("readinto returned None (a non-blocking file)");
    }
    size_t num_read = res.cast<size_t>();
    if (num_read == 0) {
      if (fill > 0) {  // an unterminated final record
        scan.record(buf.data(), fill, base, static_cast<long long>(fill));
      }
      break;
    }
    fill += num_read;
    const char* data = buf.data();
    size_t pos = 0;
    while (! scan.done) {
      const void* nl = std::memchr(data + pos, '\n', fill - pos);
      if (nl == nullptr) {
        break;
      }
      size_t end = static_cast<const char*>(nl) - data;
      scan.record(data + pos, end - pos, base + static_cast<long long>(pos),
                  static_cast<long long>(end + 1 - pos));
      pos = end + 1;
    }
    if (pos > 0) {
      std::memmove(buf.data(), buf.data() + pos, fill - pos);
      fill -= pos;
      base += static_cast<long long>(pos);
    }
  }
  if (! scan.complete()) {
    return py::none();
  }

  py::object tpid = py::none();
  if (scan.has_tpid) {
    tpid = py::make_tuple(
      py::bytes(scan.tpid), scan.tpid_offset, scan.tpid_length
    );
  }
  py::list materials;
  for (size_t m = 0; m < scan.materials.size(); m++) {
    const material_record& mat = scan.materials[m];
    py::list sections;
    for (size_t i = 0; i < mat.num_sections; i++) {
      const section_record& sec = scan.sections[mat.first_section + i];
      py::object offset = py::int_(sec.offset);
      py::object length = py::int_(sec.length);
      py::object line_count = py::int_(sec.line_count);
      PyObject* entry = PyObject_CallFunctionObjArgs(
        section_entry.ptr(), offset.ptr(), length.ptr(), line_count.ptr(), NULL
      );
      if (entry == nullptr) {
        throw py::error_already_set();
      }
      sections.append(py::make_tuple(
        py::make_tuple(sec.mf, sec.mt), py::reinterpret_steal<py::object>(entry)
      ));
    }
    materials.append(py::make_tuple(
      mat.mat, py::bytes(mat.head), mat.offset, mat.length, sections, mat.repeated
    ));
  }
  return py::make_tuple(tpid, materials);
}

inline void register_tape_scan(py::module_& m) {
  // the scan of TapeIndex.from_file (see endf_parserpy/tape/index.py);
  // private, the interface may change between versions
  m.def("_tape_scan", &tape_scan, py::arg("readinto"), py::arg("chunk_bytes"),
        py::arg("ignore_missing_tpid"), py::arg("section_entry"));
}

}  // namespace cpp_tape_scan

#endif  // TAPE_SCAN_HPP
