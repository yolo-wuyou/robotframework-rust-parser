use crate::index::{Change, ScanError, Snapshot};
use crate::{
    BatchPool, Kind, Role, Section, Statement, ordered_map, predict, section_header, statements,
    tokenize,
};
use pyo3::exceptions::{PyException, PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyList, PyString};
use std::path::PathBuf;

pyo3::create_exception!(_native, ReadFailure, PyException);

#[pyclass]
struct SourceIndex(Snapshot);

type Changes = (SourceIndex, Vec<PathBuf>, Vec<u8>);

#[pymethods]
impl SourceIndex {
    #[new]
    fn new() -> Self {
        Self(Snapshot::default())
    }

    fn __len__(&self) -> usize {
        self.0.len()
    }

    #[getter]
    fn cached_bytes(&self) -> usize {
        self.0.byte_count()
    }

    #[getter]
    fn stored_bytes(&self) -> usize {
        self.0.stored_bytes()
    }

    #[getter]
    fn evicted_files(&self) -> usize {
        self.0.evicted_files()
    }

    fn trim(&mut self, max_bytes: usize) {
        self.0.trim(max_bytes);
    }

    fn content<'py>(&self, py: Python<'py>, index: usize) -> PyResult<Bound<'py, PyBytes>> {
        let raw = self
            .0
            .content(index)
            .ok_or_else(|| PyIndexError::new_err(index))?;
        Ok(PyBytes::new(py, &raw))
    }

    fn refresh(
        &self,
        py: Python<'_>,
        paths: Vec<PathBuf>,
        edges: Vec<Vec<usize>>,
        forced: Vec<usize>,
        threads: usize,
    ) -> PyResult<Changes> {
        let delta = py
            .detach(|| {
                self.0
                    .scan_graph(paths, edges, &forced, threads, |p| std::fs::read(p))
            })
            .map_err(|err| match err {
                ScanError::Read(i, cause) => ReadFailure::new_err((i, cause.to_string())),
                ScanError::Invalid(msg) => PyValueError::new_err(msg),
                ScanError::Pool(msg) => PyValueError::new_err(msg),
            })?;
        let mut events = if delta.changed.is_empty() {
            Vec::new()
        } else {
            vec![0; delta.next.len()]
        };
        for (i, kind) in delta.changed {
            events[i] = match kind {
                Change::Added => 1,
                Change::Modified => 2,
                Change::Invalidated => 3,
            };
        }
        Ok((Self(delta.next), delta.removed, events))
    }
}

// Zero means ordinary RF dispatch. Positive offsets identify indented
// statements. A negative hint encodes a section at the bitwise inverse offset.
type Rows<'py> = (Vec<Bound<'py, PyList>>, Vec<isize>);
type RawChunk<'py> = (Vec<Bound<'py, PyList>>, Option<(usize, usize)>);

/// Reuse the RF class and its constants so downstream code sees genuine mutable tokens.
#[pyclass(frozen)]
struct Factory {
    class: Py<PyAny>,
    none: Py<PyAny>,
    separator: Py<PyAny>,
    eol: Py<PyAny>,
    comment: Py<PyAny>,
    continuation: Py<PyAny>,
    keyword: Py<PyAny>,
    argument: Py<PyAny>,
    assign: Py<PyAny>,
    var: Py<PyAny>,
    variable: Py<PyAny>,
    option: Py<PyAny>,
    return_statement: Py<PyAny>,
    setting_header: Py<PyAny>,
    variable_header: Py<PyAny>,
    test_header: Py<PyAny>,
    task_header: Py<PyAny>,
    keyword_header: Py<PyAny>,
    comment_header: Py<PyAny>,
    indent: Py<PyString>,
}

impl Factory {
    fn build<'py>(
        &self,
        py: Python<'py>,
        rows: Vec<Statement<'_>>,
        classify: bool,
    ) -> PyResult<Rows<'py>> {
        let class = self.class.bind(py);
        let mut output = Vec::with_capacity(rows.len());
        let mut hints = Vec::with_capacity(rows.len());
        let mut line = 0;
        let mut lineno = line.into_pyobject(py)?;
        // Keep one short spelling per position, scoped to this conversion
        // chunk. Never intern input globally or share mutable Token objects.
        let reuse = rows.len() >= 16;
        let mut recent: [Option<(&str, Bound<'py, PyString>)>; 16] = std::array::from_fn(|_| None);
        for row in rows {
            let candidate = classify.then(|| predict(&row)).flatten();
            let header = if classify && candidate.is_none() {
                section_header(&row)
            } else {
                None
            };
            let index = candidate.map_or(0, |c| c.first);
            let unclassified = match header {
                Some((_, Section::Settings)) => &self.setting_header,
                Some((_, Section::Variables)) => &self.variable_header,
                Some((_, Section::Tests)) => &self.test_header,
                Some((_, Section::Tasks)) => &self.task_header,
                Some((_, Section::Keywords)) => &self.keyword_header,
                Some((_, Section::Comments)) => &self.comment_header,
                None => &self.none,
            };
            let tokens = PyList::empty(py);
            for (i, t) in row.into_iter().enumerate() {
                if i < index && t.kind == Kind::Data {
                    tokens.append(t.column)?;
                    continue;
                }
                let kind = match t.kind {
                    Kind::Separator => &self.separator,
                    Kind::Eol => &self.eol,
                    Kind::Comment => &self.comment,
                    Kind::Continuation => &self.continuation,
                    Kind::Data => match candidate.map(|c| c.role(i)) {
                        None => unclassified,
                        Some(Role::Keyword) => &self.keyword,
                        Some(Role::Argument) => &self.argument,
                        Some(Role::Assign) => &self.assign,
                        Some(Role::Var) => &self.var,
                        Some(Role::Variable) => &self.variable,
                        Some(Role::Option) => &self.option,
                        Some(Role::Return) => &self.return_statement,
                    },
                };
                if line != t.line {
                    line = t.line;
                    lineno = line.into_pyobject(py)?;
                }
                let object = if t.value == "    " {
                    class.call1((kind, &self.indent, &lineno, t.column))?
                } else if reuse && i < recent.len() && (2..=128).contains(&t.value.len()) {
                    match &recent[i] {
                        Some((last, value)) if *last == t.value => {
                            class.call1((kind, value, &lineno, t.column))?
                        }
                        _ => {
                            let value = PyString::new(py, t.value);
                            let token = class.call1((kind, &value, &lineno, t.column))?;
                            recent[i] = Some((t.value, value));
                            token
                        }
                    }
                } else {
                    class.call1((kind, t.value, &lineno, t.column))?
                };
                tokens.append(object)?;
            }
            // Both indices are bounded by the length of the allocated row.
            hints.push(header.map_or(index as isize, |(i, _)| !(i as isize)));
            output.push(tokens);
        }
        Ok((output, hints))
    }
}

fn borrow_inputs<'a>(py: Python<'a>, inputs: &'a [Py<PyString>]) -> PyResult<Vec<&'a str>> {
    inputs.iter().map(|s| s.bind(py).to_str()).collect()
}

#[pyclass(frozen)]
struct WindowPool(BatchPool);

#[pymethods]
impl WindowPool {
    #[new]
    fn new(py: Python<'_>, threads: usize) -> PyResult<Self> {
        py.detach(|| BatchPool::new(threads))
            .map(Self)
            .map_err(PyValueError::new_err)
    }
}

#[pymethods]
impl Factory {
    #[new]
    fn new(py: Python<'_>, class: &Bound<'_, PyAny>) -> PyResult<Self> {
        Ok(Self {
            none: py.None(),
            separator: class.getattr("SEPARATOR")?.unbind(),
            eol: class.getattr("EOL")?.unbind(),
            comment: class.getattr("COMMENT")?.unbind(),
            continuation: class.getattr("CONTINUATION")?.unbind(),
            keyword: class.getattr("KEYWORD")?.unbind(),
            argument: class.getattr("ARGUMENT")?.unbind(),
            assign: class.getattr("ASSIGN")?.unbind(),
            var: class.getattr("VAR")?.unbind(),
            variable: class.getattr("VARIABLE")?.unbind(),
            option: class.getattr("OPTION")?.unbind(),
            return_statement: class.getattr("RETURN_STATEMENT")?.unbind(),
            setting_header: class.getattr("SETTING_HEADER")?.unbind(),
            variable_header: class.getattr("VARIABLE_HEADER")?.unbind(),
            test_header: class.getattr("TESTCASE_HEADER")?.unbind(),
            task_header: class.getattr("TASK_HEADER")?.unbind(),
            keyword_header: class.getattr("KEYWORD_HEADER")?.unbind(),
            comment_header: class.getattr("COMMENT_HEADER")?.unbind(),
            indent: PyString::new(py, "    ").unbind(),
            class: class.clone().unbind(),
        })
    }

    /// Bound the number of live RF objects when an iterator consumer only
    /// needs one logical statement at a time. Never split a statement.
    fn raw_chunk<'py>(
        &self,
        py: Python<'py>,
        text: &str,
        data_only: bool,
        offset: usize,
        first_line: usize,
    ) -> PyResult<RawChunk<'py>> {
        let source = text
            .get(offset..)
            .ok_or_else(|| PyValueError::new_err("Invalid byte offset"))?;
        if first_line == 0 || first_line.checked_add(source.len()).is_none() {
            return Err(PyValueError::new_err("Invalid line number"));
        }
        let (rows, next) = py.detach(|| {
            let mut rows = Vec::new();
            let mut count = 0;
            for (row, cursor) in crate::tokenizer::positioned(source, data_only, first_line) {
                count += row.len();
                rows.push(row);
                if count >= 384 || rows.len() >= 48 {
                    return (rows, cursor.map(|(i, line)| (offset + i, line)));
                }
            }
            (rows, None)
        });
        Ok((self.build(py, rows, false)?.0, next))
    }

    fn scan<'py>(
        &self,
        py: Python<'py>,
        text: &str,
        data_only: bool,
        predict: bool,
    ) -> PyResult<Rows<'py>> {
        if text.len() <= 128 * 1024 {
            return self.build(py, py.detach(|| tokenize(text, data_only)), predict);
        }
        // Bound the overlap between borrowed Rust descriptors and owned Python tokens.
        let mut input = statements(text, data_only);
        let mut output = (Vec::new(), Vec::new());
        loop {
            let rows = py.detach(|| input.by_ref().take(1024).collect::<Vec<_>>());
            if rows.is_empty() {
                return Ok(output);
            }
            let (tokens, hints) = self.build(py, rows, predict)?;
            output.0.extend(tokens);
            output.1.extend(hints);
        }
    }

    #[pyo3(signature = (texts, data_only, predict, threads, pool=None))]
    fn scan_many<'py>(
        &self,
        py: Python<'py>,
        texts: Vec<Py<PyString>>,
        data_only: bool,
        predict: bool,
        threads: usize,
        pool: Option<&WindowPool>,
    ) -> PyResult<Vec<Rows<'py>>> {
        let sources = borrow_inputs(py, &texts)?;
        let batch = py
            .detach(|| match pool {
                Some(pool) => Ok(pool.0.map(&sources, |s| tokenize(s, data_only))),
                None => ordered_map(&sources, threads, |s| tokenize(s, data_only)),
            })
            .map_err(PyValueError::new_err)?;
        batch
            .into_iter()
            .map(|rows| self.build(py, rows, predict))
            .collect()
    }
}

#[pyfunction(signature=(texts, threads=1, data_only=false))]
fn count_many(
    py: Python<'_>,
    texts: Vec<Py<PyString>>,
    threads: usize,
    data_only: bool,
) -> PyResult<Vec<usize>> {
    let sources = borrow_inputs(py, &texts)?;
    py.detach(|| {
        ordered_map(&sources, threads, |s| {
            statements(s, data_only).map(|row| row.len()).sum()
        })
    })
    .map_err(PyValueError::new_err)
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<SourceIndex>()?;
    module.add("ReadFailure", module.py().get_type::<ReadFailure>())?;
    module.add_class::<Factory>()?;
    module.add_class::<WindowPool>()?;
    module.add_function(wrap_pyfunction!(count_many, module)?)?;
    module.add("release", !cfg!(debug_assertions))?;
    Ok(())
}
