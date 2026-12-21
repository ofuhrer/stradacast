//! Instantaneous sensible heat and phase exchange at warm bare pavement.
//! Water at the melting point is the reference for phase enthalpy.
use crate::processes::{FREEZE, LV};

pub struct Contact {
    pub temperature: f64,
    pub phase: f64,
}

/// First charge the sensible heat of the input. Positive phase melts snow.
/// Under extreme cold input a negative phase can freeze pre-existing water.
pub fn equilibrate(t: f64, capacity: f64, sensible: f64, snow: f64, water: f64) -> Contact {
    let energy = capacity * t + sensible;
    let required = energy / FREEZE;
    let phase = required.clamp(-water, snow);
    let temperature = if required == phase {
        0.
    } else {
        (energy - phase * FREEZE) / capacity
    };
    Contact { temperature, phase }
}

/// A freshly melted film can evaporate on the area not already represented
/// by the pooled-water flux. Limit its *additional* loss to the residual
/// drying demand and the top volume's remaining sensible heat above zero.
pub fn mobile(melt: f64, sensible: f64, pooled: f64, demand: f64, interface_demand: f64) -> f64 {
    if demand <= 0. || melt <= 0. || interface_demand <= 0. {
        return 0.;
    }
    let dry = (1. - pooled / demand).clamp(0., 1.);
    (dry * melt.min(interface_demand))
        .min((demand - pooled).max(0.))
        .min((sensible / LV - pooled).max(0.))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cold_content_and_exhaustion() {
        let c = 40_000.;
        for t in [0.00001, 0.01, 1., 20.] {
            for input in [-10000., -20., 0., 40.] {
                for mass in [1e-10, 0.001, 0.1] {
                    let x = equilibrate(t, c, input, mass, 0.01);
                    assert!((-0.01..=mass).contains(&x.phase));
                    assert!((c * (x.temperature - t) + FREEZE * x.phase - input).abs() < 1e-8);
                    if x.temperature > 0. {
                        assert_eq!(x.phase, mass);
                    }
                    if x.temperature < 0. {
                        assert_eq!(x.phase, -0.01);
                    }
                }
            }
        }
        let x = equilibrate(1., c, -6600., 0.2, 0.);
        assert_eq!(x.phase, 0.1);
        assert_eq!(x.temperature, 0.);
    }

    #[test]
    fn exposure_is_shared() {
        assert_eq!(mobile(0.1, 1e6, 0.01, 0.02, 0.006), 0.003);
        assert_eq!(mobile(0.1, 1e6, 0.01, 0.02, -0.001), 0.);
        assert_eq!(mobile(0.1, 100., 0.01, 0.02, 0.006), 0.);
        assert_eq!(mobile(0.1, 1e6, 0.02, 0.02, 0.006), 0.);
        assert_eq!(mobile(0.1, 250., 0., 0.02, 0.006), 0.0001);
        for melt in [0., 0.0001, 0.1] {
            for d in [0., 0.00001, 0.01] {
                for wet in [0., 0.3, 1.] {
                    let extra = mobile(melt, 100., wet * d, d, d);
                    assert!(extra >= 0. && extra <= melt && extra + wet * d <= d + 1e-14);
                    if extra > 0. {
                        assert!((extra + wet * d) * LV <= 100. + 1e-12);
                    }
                }
            }
        }
    }
}
