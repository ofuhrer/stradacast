//! Wheel-track heat entering the pavement system, in W/m².
//! Bare includes wet pavement. Ice and frost occupy the same thermal node.
#[derive(Debug)]
pub struct Heat {
    pub bare: f64,
    pub snow: f64,
    pub ice: f64,
    pub untapped: f64,
}

/// Convert kg/m² to depth in mm, then fill the texture depression.
pub fn fraction(mass: f64, rho: f64, texture_mm: f64) -> f64 {
    if mass <= 0. {
        0.
    } else if texture_mm == 0. {
        1.
    } else {
        (1000. * mass / (rho * texture_mm)).min(1.)
    }
}

pub fn distribute(
    potential: f64,
    contact: f64,
    snow: f64,
    density: f64,
    ice: f64,
    texture_mm: f64,
) -> Heat {
    let s = fraction(snow, density, texture_mm);
    let i = (1. - s) * fraction(ice, 917., texture_mm);
    let bare = 1. - s - i;
    Heat {
        bare: potential * bare,
        snow: (potential - 0.5 * contact) * s,
        ice: (potential - 0.75 * contact) * i,
        untapped: contact * (0.5 * s + 0.75 * i),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn contact_limits() {
        let dry = distribute(12., 6., 0., 100., 0., 0.3);
        assert_eq!(dry.bare, 12.);
        assert_eq!(dry.untapped, 0.);
        let white = distribute(12., 6., 1., 100., 2., 0.3);
        assert_eq!((white.snow, white.ice, white.untapped), (9., 0., 3.));
        let ice = distribute(12., 6., 0., 100., 1., 0.3);
        assert_eq!((ice.bare, ice.ice, ice.untapped), (0., 7.5, 4.5));
        let mixed = distribute(12., 0., 0.015, 100., 1., 0.3);
        assert_eq!((mixed.bare, mixed.snow, mixed.ice), (0., 6., 6.));
    }

    #[test]
    fn budget() {
        for h in [0., 12., 31.5] {
            for c in [0., h / 2., h] {
                for snow in [0., 0.001, 0.03, 3.] {
                    for ice in [0., 0.03, 0.3, 1.] {
                        for depth in [0., 0.3, 1.] {
                            let r = distribute(h, c, snow, 200., ice, depth);
                            let terms = [r.bare, r.snow, r.ice, r.untapped];
                            assert!(terms.iter().all(|x| *x >= 0.));
                            assert!((terms.iter().sum::<f64>() - h).abs() < 1e-12);
                        }
                    }
                }
            }
        }
    }
}
