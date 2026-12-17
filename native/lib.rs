mod column;
mod processes;
use column::{MATERIAL, MET, OUTPUT, Run, STATE};
use numpy::{
    PyReadonlyArray2, PyReadonlyArray3, PyReadwriteArray2, PyReadwriteArray3, PyUntypedArrayMethods,
};
use processes::{Active, Processes};
use pyo3::{exceptions::PyValueError, prelude::*};
use rayon::prelude::*;

#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn advance(
    py: Python<'_>,
    mut state: PyReadwriteArray2<'_, f64>,
    forcing: PyReadonlyArray3<'_, f64>,
    sun: PyReadonlyArray2<'_, f64>,
    materials: PyReadonlyArray2<'_, f64>,
    actions: PyReadonlyArray2<'_, f64>,
    mut output: PyReadwriteArray3<'_, f64>,
    dt: usize,
    stride: usize,
    threads: usize,
) -> PyResult<()> {
    let n = state.shape()[0];
    let hours = forcing.shape()[1].saturating_sub(1);
    let count = actions.shape()[0];
    if n == 0
        || dt == 0
        || 300 % dt != 0
        || stride == 0
        || count % stride != 0
        || hours == 0
        || count != hours * (3600 / dt)
        || threads == 0
        || state.shape() != [n, STATE]
        || forcing.shape() != [n, hours + 1, MET]
        || sun.shape() != [n, hours * 12]
        || actions.shape() != [count, 2]
        || materials.shape() != [n, MATERIAL]
        || output.shape() != [n, count / stride, OUTPUT]
        || !state.is_c_contiguous()
        || !forcing.is_c_contiguous()
        || !sun.is_c_contiguous()
        || !materials.is_c_contiguous()
        || !actions.is_c_contiguous()
        || !output.is_c_contiguous()
    {
        return Err(PyValueError::new_err(
            "Invalid batch shape, memory order or time resolution",
        ));
    }
    let x = state.as_slice_mut()?;
    let weather = forcing.as_slice()?;
    let beam = sun.as_slice()?;
    let params = materials.as_slice()?;
    let result = output.as_slice_mut()?;
    let run = Run {
        dt,
        stride,
        schedule: actions.as_slice()?,
    };
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(threads)
        .build()
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    py.detach(|| {
        pool.install(|| {
            x.par_chunks_exact_mut(STATE)
                .zip(weather.par_chunks_exact((hours + 1) * MET))
                .zip(beam.par_chunks_exact(hours * 12))
                .zip(params.par_chunks_exact(MATERIAL))
                .zip(result.par_chunks_exact_mut(count / stride * OUTPUT))
                .for_each(|((((s, w), b), m), o)| run.advance::<Active>(s, w, b, m, o));
        })
    });
    Ok(())
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("MODEL_VERSION", Active::VERSION)?;
    m.add("STATE_VERSION", 1)?;
    m.add_function(wrap_pyfunction!(advance, m)?)?;
    Ok(())
}
