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

/// Misma tabla que core/multiview.py (_SHAPES). Compara el objeto de Python igual que el diccionario,
/// así cualquier valor (negativos, enormes, texto) da el mismo resultado. Prueba de interoperabilidad, no de rendimiento.
#[pyfunction]
fn grid_shape(n: &Bound<'_, PyAny>) -> PyResult<(usize, usize)> {
    const SHAPES: [(i32, (usize, usize)); 6] = [(2, (1, 2)), (4, (2, 2)), (6, (2, 3)), (8, (2, 4)), (10, (2, 5)), (12, (3, 4))];
    for (k, shape) in SHAPES {
        if n.eq(k)? {
            return Ok(shape);
        }
    }
    Ok((2, 2))
}

#[pymodule]
fn adv_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", ENGINE_VERSION)?;
    m.add_function(wrap_pyfunction!(engine_version, m)?)?;
    m.add_function(wrap_pyfunction!(health_check, m)?)?;
    m.add_function(wrap_pyfunction!(grid_shape, m)?)?;
    Ok(())
}
