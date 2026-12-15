use pyo3::prelude::*;

const ENGINE_VERSION: &str = "0.1.0";

#[pyfunction]
fn engine_version() -> &'static str {
    ENGINE_VERSION
}

#[pyfunction]
fn health_check() -> bool {
    true
}

#[pymodule]
fn adv_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", ENGINE_VERSION)?;
    m.add_function(wrap_pyfunction!(engine_version, m)?)?;
    m.add_function(wrap_pyfunction!(health_check, m)?)?;
    Ok(())
}
