//! Time integration of a receding snow patch at fixed local melt power.
use crate::contact::Heat;

pub struct Footprint {
    pub area: f64,
    pub threshold: f64,
    pub retreat: bool,
}

pub struct Interval {
    pub melted: f64, // kg/m² of road
    pub area: f64,   // time-mean fraction of road covered by snow
    pub clear: f64,  // fraction of step after complete disappearance
}

impl Footprint {
    pub fn new(mass: f64, density: f64, texture: f64, retreat: bool) -> Self {
        let fraction = crate::contact::fraction(mass, density, texture);
        Self {
            area: if retreat && fraction > 0. && fraction < 1. {
                fraction.cbrt().powi(2)
            } else {
                fraction
            },
            threshold: density * texture / 1000.,
            retreat,
        }
    }

    /// Dose is the mass that could melt per unit snow area over the whole step.
    /// For dm/dD = -(m/M)^(2/3), the cube root of m falls linearly.
    pub fn integrate(&self, mass: f64, dose: f64) -> Interval {
        if mass == 0. || dose <= 0. {
            return Interval {
                melted: 0.,
                area: self.area,
                clear: if mass == 0. { 1. } else { 0. },
            };
        }
        let (melted, end) = if self.retreat && self.threshold > 0. {
            let full = (mass - self.threshold).max(0.);
            let partial = mass.min(self.threshold);
            let span = 3. * partial / self.area;
            let end = full + span;
            let lost = if dose <= full {
                dose
            } else if dose >= end {
                mass
            } else {
                let x = (dose - full) / span;
                // Expand 1 - (1 - x)^3 for small x.
                full + partial * x * (3. - x * (3. - x))
            };
            (lost, end)
        } else {
            let end = mass / self.area;
            (if dose >= end { mass } else { self.area * dose }, end)
        };
        let melted = melted.min(mass);
        Interval {
            melted,
            area: (melted / dose).min(self.area),
            clear: (1. - end / dose).max(0.),
        }
    }
}

/// The snow-free part can still be icy. Average contact power once.
pub fn heat(open: &Heat, area: f64, potential: f64, contact: f64) -> Heat {
    Heat {
        snow: area * (potential - 0.5 * contact),
        ice: (1. - area) * open.ice,
        bare: (1. - area) * open.bare,
        untapped: area * 0.5 * contact + (1. - area) * open.untapped,
    }
}

#[derive(Debug)]
pub struct Loss {
    pub snow: f64,
    pub water: f64,
    pub ice: f64,
    pub frost: f64,
}

/// Partition a positive atmospheric demand among mutually exclusive
/// exposed surfaces. Unused demand on a dry fraction cannot remove mass
/// from another patch. Deposition is handled separately by the column.
pub fn drying(
    demand: f64,
    snow: f64,
    water: f64,
    ice: f64,
    frost: f64,
    density: f64,
    texture: f64,
) -> Loss {
    let s = Footprint::new(snow, density, texture, true).area;
    let wet = (1. - s) * crate::contact::fraction(water, 1000., texture);
    let frozen = (1. - s - wet).max(0.) * crate::contact::fraction(ice + frost, 917., texture);
    let available = demand * frozen;
    let deposit = frost.min(available);
    Loss {
        snow: snow.min(demand * s),
        water: water.min(demand * wet),
        ice: ice.min(available - deposit),
        frost: deposit,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loss_composes_across_full_partial_and_clear_intervals() {
        for texture in [0., 0.3] {
            for initial in [0., 1e-10, 0.015, 0.03, 0.05, 1.] {
                for dose in [0., 0.001, 0.02, 0.08, 0.1, 2.] {
                    let patch = |mass| Footprint::new(mass, 100., texture, true);
                    let whole = patch(initial).integrate(initial, dose);
                    let first = patch(initial).integrate(initial, dose * 0.4);
                    let rest = initial - first.melted;
                    let second = patch(rest).integrate(rest, dose * 0.6);
                    assert!((whole.melted - first.melted - second.melted).abs() < 1e-13);
                    assert!((whole.area - 0.4 * first.area - 0.6 * second.area).abs() < 1e-12);
                    assert!((whole.clear - 0.4 * first.clear - 0.6 * second.clear).abs() < 1e-10);
                    assert!((whole.area * dose - whole.melted).abs() < 1e-13);
                    assert!(whole.melted <= initial && whole.clear + whole.area <= 1. + 1e-14);
                }
            }
        }
    }

    #[test]
    fn exact_disappearance_and_residual_contact() {
        // 1/8 texture mass -> 1/4 area. Required dose = 3 * 0.00375 / 0.25.
        let patch = Footprint::new(0.00375, 100., 0.3, true);
        let step = patch.integrate(0.00375, 0.09);
        assert_eq!(step.melted, 0.00375);
        assert!((step.clear - 0.5).abs() < 1e-14);
        let open = crate::contact::distribute(12., 6., 0., 100., 1., 0.3);
        let h = heat(&open, step.area, 12., 6.);
        assert_eq!(h.bare, 0.);
        assert!((h.snow + h.ice + h.untapped - 12.).abs() < 1e-14);
        let fixed = Footprint::new(0.015, 100., 0.3, false).integrate(0.015, 0.12);
        assert_eq!(fixed.melted, 0.015);
        assert!((fixed.clear - 0.75).abs() < 1e-14);
    }

    #[test]
    fn drying_area_and_store_limits() {
        let dry = |w| drying(0.01, 0., w, 0., 0., 100., 0.3);
        assert_eq!(dry(0.).water, 0.);
        assert!((dry(0.15).water - 0.005).abs() < 1e-14);
        assert_eq!(dry(0.3).water, 0.01);
        for s in [0., 0.001, 0.03, 1.] {
            for w in [0., 0.002, 0.3, 1.] {
                for texture in [0., 0.3] {
                    for q in [0., 0.01, 2.] {
                        let l = drying(q, s, w, 0.15, 0.01, 100., texture);
                        assert!((0. ..=s).contains(&l.snow) && (0. ..=w).contains(&l.water));
                        assert!((0. ..=0.15).contains(&l.ice) && (0. ..=0.01).contains(&l.frost));
                        assert!(l.water + l.ice + l.snow + l.frost <= q + 1e-14);
                        if s >= 0.03 {
                            assert_eq!(l.water + l.ice + l.frost, 0.);
                        }
                    }
                }
            }
        }
    }
}
