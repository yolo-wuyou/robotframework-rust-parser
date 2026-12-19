use crate::{Kind, Statement, ordered_map, plain_call, tokenize};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyList, PyString};

type Rows<'py> = (Vec<Bound<'py, PyList>>, Vec<usize>);

/// Reuse the RF class and its constants so downstream code sees genuine mutable tokens.
struct Factory<'py> {
    class: Bound<'py, PyAny>,
    none: Bound<'py, PyAny>,
    separator: Bound<'py, PyAny>,
    eol: Bound<'py, PyAny>,
    comment: Bound<'py, PyAny>,
    continuation: Bound<'py, PyAny>,
    keyword: Bound<'py, PyAny>,
    argument: Bound<'py, PyAny>,
}

impl<'py> Factory<'py> {
    fn new(py: Python<'py>) -> PyResult<Self> {
        let class = py.import("robot.parsing.lexer.tokens")?.getattr("Token")?;
        Ok(Self {
            none: py.None().into_bound(py),
            separator: class.getattr("SEPARATOR")?,
            eol: class.getattr("EOL")?,
            comment: class.getattr("COMMENT")?,
            continuation: class.getattr("CONTINUATION")?,
            keyword: class.getattr("KEYWORD")?,
            argument: class.getattr("ARGUMENT")?,
            class,
        })
    }

    fn build(&self, rows: Vec<Statement<'_>>, predict: bool) -> PyResult<Rows<'py>> {
        let py = self.class.py();
        let mut output = Vec::with_capacity(rows.len());
        let mut hints = Vec::with_capacity(rows.len());
        for row in rows {
            let index = if predict {
                plain_call(&row).unwrap_or(0)
            } else {
                0
            };
            let tokens = PyList::empty(py);
            for (i, t) in row.into_iter().enumerate() {
                let kind = match t.kind {
                    Kind::Separator => &self.separator,
                    Kind::Eol => &self.eol,
                    Kind::Comment => &self.comment,
                    Kind::Continuation => &self.continuation,
                    Kind::Data if index == 0 || i < index => &self.none,
                    Kind::Data if index == i => &self.keyword,
                    Kind::Data => &self.argument,
                };
                tokens.append(self.class.call1((kind, t.value, t.line, t.column))?)?;
            }
            hints.push(index);
            output.push(tokens);
        }
        Ok((output, hints))
    }
}

#[pyfunction]
fn scan<'py>(py: Python<'py>, text: &str, data_only: bool, predict: bool) -> PyResult<Rows<'py>> {
    let rows = py.detach(|| tokenize(text, data_only));
    Factory::new(py)?.build(rows, predict)
}

fn borrow_inputs<'a>(py: Python<'a>, inputs: &'a [Py<PyString>]) -> PyResult<Vec<&'a str>> {
    inputs.iter().map(|s| s.bind(py).to_str()).collect()
}

#[pyfunction]
fn scan_many<'py>(
    py: Python<'py>,
    texts: Vec<Py<PyString>>,
    data_only: bool,
    predict: bool,
    threads: usize,
) -> PyResult<Vec<Rows<'py>>> {
    let sources = borrow_inputs(py, &texts)?;
    let batch = py
        .detach(|| ordered_map(&sources, threads, |s| tokenize(s, data_only)))
        .map_err(PyValueError::new_err)?;
    let factory = Factory::new(py)?;
    batch
        .into_iter()
        .map(|rows| factory.build(rows, predict))
        .collect()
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
            tokenize(s, data_only).iter().map(Vec::len).sum()
        })
    })
    .map_err(PyValueError::new_err)
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(scan, module)?)?;
    module.add_function(wrap_pyfunction!(scan_many, module)?)?;
    module.add_function(wrap_pyfunction!(count_many, module)?)?;
    module.add("release", !cfg!(debug_assertions))?;
    Ok(())
}
