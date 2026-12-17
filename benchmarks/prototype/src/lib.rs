//! Four-layer numerical trial. No production forecast logic lives here.
use rayon::prelude::*;

const N: usize = 9;
fn advance(s: &mut [f64], weather: &[f64]) {
    let [
        mut t,
        mut a,
        mut b,
        mut c,
        mut w,
        mut i,
        mut snow,
        mut q,
        mut m,
    ] = <[f64; N]>::try_from(&*s).unwrap();
    for step in weather.chunks_exact(4) {
        let [air, sw, rain, solid] = <[f64; 4]>::try_from(step).unwrap();
        let incoming = 60.0 * (11.0 * (air - t) + sw * if snow > 0.01 { 0.4 } else { 0.83 } - 40.0);
        let ab = 60.0 * 40.0 * (a - t);
        let bc = 60.0 * 20.0 * (b - a);
        let cd = 60.0 * 8.0 * (c - b);
        a += (bc - ab) / 120000.0;
        b += (cd - bc) / 280000.0;
        c -= cd / 720000.0;
        q += incoming + rain * 334000.0;
        m += rain + solid;
        w += rain;
        snow += solid;
        let mut h = t * 40000.0 + incoming + ab;
        if h < 0.0 && w > 0.0 {
            let frozen = w.min(-h / 334000.0);
            w -= frozen;
            i += frozen;
            h += frozen * 334000.0;
        } else if h > 0.0 && snow + i > 0.0 {
            let melt_snow = snow.min(h / 334000.0);
            snow -= melt_snow;
            let melt_ice = i.min((h / 334000.0 - melt_snow).max(0.0));
            i -= melt_ice;
            w += melt_snow + melt_ice;
            h -= 334000.0 * (melt_snow + melt_ice);
        }
        t = h / 40000.0;
    }
    s.copy_from_slice(&[t, a, b, c, w, i, snow, q, m]);
}

/// # Safety
/// Caller supplies disjoint contiguous f64 arrays of shapes (count,9)
/// and (steps,4), valid for this synchronous call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn run(state: *mut f64, count: usize, weather: *const f64, steps: usize) {
    let rows = unsafe { std::slice::from_raw_parts_mut(state, count * N) };
    let forcing = unsafe { std::slice::from_raw_parts(weather, steps * 4) };
    rows.par_chunks_exact_mut(N)
        .for_each(|s| advance(s, forcing));
}
