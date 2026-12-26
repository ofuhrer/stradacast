mod column;
mod contact;
mod depletion;
mod melt;
mod processes;
mod snowcontact;
use column::{MATERIAL, MET, OUTPUT, Run, STATE};
use numpy::{
    PyReadonlyArray1, PyReadonlyArray2, PyReadonlyArray3, PyReadwriteArray2, PyReadwriteArray3,
    PyUntypedArrayMethods,
};
use processes::{Active, Processes};
use pyo3::{exceptions::PyValueError, prelude::*};
use rayon::prelude::*;

/// A bounded worker pool owned by one ensemble block. No global thread
/// count or lifetime is shared between forecast requests.
#[pyclass(frozen)]
struct Workers(rayon::ThreadPool);

#[pymethods]
impl Workers {
    #[new]
    fn new(threads: usize) -> PyResult<Self> {
        if threads == 0 {
            return Err(PyValueError::new_err("Expected positive worker count"));
        }
        rayon::ThreadPoolBuilder::new()
            .num_threads(threads)
            .build()
            .map(Self)
            .map_err(|e| PyValueError::new_err(e.to_string()))
    }
}

#[pyfunction]
#[pyo3(signature = (state, forcing, sun, materials, actions, output, dt, stride, threads, reuse=None, fields=None, workers=None, adaptive=false))]
#[allow(clippy::too_many_arguments)]
fn advance_fields(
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
    reuse: Option<PyReadonlyArray1<'_, bool>>,
    fields: Option<Vec<usize>>,
    workers: Option<&Workers>,
    adaptive: bool,
) -> PyResult<bool> {
    let n = state.shape()[0];
    let hours = forcing.shape()[1].saturating_sub(1);
    let count = actions.shape()[0];
    // Flattened trajectories are sample-major, member-minor. Sky visibility
    // and pavement properties are common to every member at a sample.
    let samples = materials.shape()[0];
    let width = fields.as_ref().map_or(OUTPUT, Vec::len);
    if n == 0
        || samples == 0
        || !n.is_multiple_of(samples)
        || dt == 0
        || 300 % dt != 0
        || stride == 0
        || count % stride != 0
        || hours == 0
        || count != hours * (3600 / dt)
        || threads == 0
        || state.shape() != [n, STATE]
        || forcing.shape() != [n, hours + 1, MET]
        || sun.shape() != [samples, hours * 12]
        || actions.shape() != [count, 2]
        || materials.shape() != [samples, MATERIAL]
        || output.shape() != [n, width, count / stride]
        || workers.is_some_and(|pool| pool.0.current_num_threads() != threads)
        || fields.as_ref().is_some_and(|selection| {
            // Reuse reads the complete leading state from an earlier output.
            reuse.is_some()
                || selection.is_empty()
                || selection.len() > OUTPUT
                || selection.iter().any(|&k| k >= OUTPUT)
        })
        || !state.is_c_contiguous()
        || !forcing.is_c_contiguous()
        || !sun.is_c_contiguous()
        || !materials.is_c_contiguous()
        || !actions.is_c_contiguous()
        || !output.is_c_contiguous()
        || reuse
            .as_ref()
            .is_some_and(|mask| mask.shape() != [n] || !mask.is_c_contiguous())
    {
        return Err(PyValueError::new_err(
            "Invalid batch shape, memory order or time resolution",
        ));
    }
    let members = n / samples;
    let reuse = reuse.as_ref().map(|mask| mask.as_slice()).transpose()?;
    let x = state.as_slice_mut()?;
    let weather = forcing.as_slice()?;
    let beam = sun.as_slice()?;
    let params = materials.as_slice()?;
    let result = output.as_slice_mut()?;
    let run = Run {
        adaptive,
        dt,
        stride,
        schedule: actions.as_slice()?,
        untreated: actions.as_slice()?.iter().all(|x| x.to_bits() == 0),
        fields: fields.as_deref(),
    };
    let local;
    let pool = match workers {
        Some(workers) => &workers.0,
        None => {
            local = Workers::new(threads)?;
            &local.0
        }
    };
    Ok(py.detach(|| {
        pool.install(|| {
            x.par_chunks_exact_mut(STATE)
                .zip(weather.par_chunks_exact((hours + 1) * MET))
                .zip(result.par_chunks_exact_mut(count / stride * width))
                .enumerate()
                .all(|(index, ((state, met), out))| {
                    // The executor has verified the previous trajectory is
                    // identical and left its checked, field-major output here.
                    if reuse.is_some_and(|mask| mask[index]) {
                        let times = count / stride;
                        for (field, value) in state.iter_mut().enumerate() {
                            *value = out[(field + 1) * times - 1];
                        }
                        return true;
                    }
                    let sample = index / members;
                    let sun_at = sample * hours * 12;
                    let material_at = sample * MATERIAL;
                    run.advance::<Active>(
                        state,
                        met,
                        &beam[sun_at..sun_at + hours * 12],
                        &params[material_at..material_at + MATERIAL],
                        out,
                    )
                })
        })
    }))
}

fn valid_output(row: &[f64]) -> bool {
    row.iter().all(|value| value.is_finite())
        && row[4..10].iter().all(|&store| store >= 0.)
        && row[26] <= 1e-5
        && row[27] <= 1e-10
        && row[28] <= 1e-12
}

#[test]
fn check_every_output_and_balance_limit() {
    let mut row = [0.; OUTPUT];
    row[26..29].copy_from_slice(&[1e-5, 1e-10, 1e-12]);
    assert!(valid_output(&row));
    for k in 0..OUTPUT {
        let mut trial = row;
        trial[k] = f64::NAN;
        assert!(!valid_output(&trial));
        trial[k] = -1.;
        assert_eq!(valid_output(&trial), !(4..10).contains(&k));
        trial[k] = 1.;
        assert_eq!(valid_output(&trial), !(26..29).contains(&k));
    }
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add(
        "PACKAGE_VERSION",
        env!("CARGO_PKG_VERSION").replace("-dev.", ".dev"),
    )?;
    m.add("MODEL_VERSION", Active::VERSION)?;
    m.add("STATE_VERSION", 1)?;
    m.add("ADAPTIVE_SNOW", 1)?;
    m.add_class::<Workers>()?;
    m.add_function(wrap_pyfunction!(advance_fields, m)?)?;
    Ok(())
}
