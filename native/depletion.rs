//! Fractional wheel exposure and mass-conserving snow wear.
use crate::contact::fraction;

pub fn rate(snow: f64) -> f64 {
    let scaled = snow / 0.2;
    0.45 + 0.90 / (1. + scaled * scaled)
}

fn loss(mass: f64, dose: f64) -> f64 {
    mass * -(-dose).exp_m1()
}

/// Exposure is equivalent traffic hours over one solver step. The old
/// packing fraction is internal. Only exported solids leave the column.
#[allow(clippy::too_many_arguments)]
pub fn wear(
    snow: &mut f64,
    ice: &mut f64,
    frost: &mut f64,
    density: f64,
    texture: f64,
    mode: u8,
    exposure: f64,
    smooth: bool,
) -> (f64, f64) {
    if exposure <= 0. || mode & 3 == 0 || (*snow == 0. && *ice == 0. && *frost == 0.) {
        return (0., 0.);
    }
    let initial = *snow;
    let moved = if mode & 1 == 0 || initial == 0. {
        0.
    } else if smooth {
        let mid = initial * (-0.5 * exposure * rate(initial)).exp();
        loss(initial, exposure * rate(mid))
    } else {
        loss(initial, exposure * if initial < 0.2 { 1.35 } else { 0.45 })
    };
    *snow -= moved;
    let packed = 0.556 * moved;
    let mut exported = moved - packed;
    if mode & 2 != 0 {
        let mass = if smooth {
            initial - 0.5 * moved
        } else {
            initial
        };
        let dose = exposure * (1. - fraction(mass, density, texture));
        // At complete shielding no ice is exposed. Keep the new packed
        // mass, with no wear during this step.
        if dose == 0. {
            *ice += packed;
            return (exported, packed);
        }
        let removed = loss(*ice, 0.319 * dose);
        let frost_loss = loss(*frost, 1.16 * dose);
        *ice -= removed;
        *frost -= frost_loss;
        exported += removed + frost_loss;
        // New compacted ice is exposed for half a step on average.
        if smooth {
            let packed_loss = loss(packed, 0.5 * 0.319 * dose);
            *ice += packed - packed_loss;
            return (exported + packed_loss, packed);
        }
    }
    *ice += packed;
    (exported, packed)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn step(mut snow: f64, mode: u8, hours: f64) -> [f64; 5] {
        let (mut ice, mut frost) = (2., 1.);
        let (out, packed) = wear(
            &mut snow, &mut ice, &mut frost, 100., 0.3, mode, hours, true,
        );
        [snow, ice, frost, out, packed]
    }

    #[test]
    fn continuity_at_old_boundaries_and_texture_depth() {
        for boundary in [0.01, 0.03, 0.2] {
            let a = step(boundary - 1e-10, 3, 1. / 60.);
            let b = step(boundary + 1e-10, 3, 1. / 60.);
            for (x, y) in a.into_iter().zip(b) {
                assert!((x - y).abs() < 1e-8);
            }
        }
        assert!((rate(0.) - 1.35).abs() < 1e-15);
        assert!((rate(0.2) - 0.9).abs() < 1e-15);
        assert!((rate(1e9) - 0.45).abs() < 1e-15);
    }

    #[test]
    fn partial_shielding_and_exact_limits() {
        for snow in [0., 0.0075, 0.015, 0.03, 100.] {
            let [s, i, f, _, packed] = step(snow, 2, 1.);
            let open = (1. - snow / 0.03).max(0.);
            assert_eq!((s, packed), (snow, 0.));
            assert!((i - 2. * (-0.319 * open).exp()).abs() < 1e-14);
            assert!((f - (-1.16 * open).exp()).abs() < 1e-14);
        }
    }

    #[test]
    fn simultaneous_wear_is_conservative() {
        for snow in [0., 1e-10, 0.01, 0.02, 0.2, 1., 10.] {
            for mode in 0..4 {
                for hours in [0., 1. / 60., 1., 500.] {
                    let [s, i, f, out, packed] = step(snow, mode, hours);
                    assert!([s, i, f, out, packed].iter().all(|&x| x >= 0.));
                    assert!((s + i + f + out - (snow + 3.)).abs() < 1e-12);
                    assert!((packed - 0.556 * (snow - s)).abs() < 1e-13);
                    if mode == 0 || hours == 0. {
                        assert_eq!([s, i, f, out, packed], [snow, 2., 1., 0., 0.]);
                    }
                }
            }
        }
    }

    #[test]
    fn finer_steps_converge_under_depletion() {
        let simulate = |n| {
            let (mut s, mut i, mut f) = (0.22, 1., 1.);
            for _ in 0..n {
                wear(&mut s, &mut i, &mut f, 100., 0.3, 3, 4. / n as f64, true);
            }
            [s, i, f]
        };
        let reference = simulate(16384);
        let error = |n| {
            simulate(n)
                .into_iter()
                .zip(reference)
                .map(|(x, y)| (x - y).abs())
                .sum::<f64>()
        };
        assert!(error(480) < error(60));
        assert!(error(480) < 1e-5);
    }
}
