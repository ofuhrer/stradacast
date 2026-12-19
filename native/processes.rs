//! Constitutive laws for the road column. No time integration or I/O.
//! Use °C, Pa, m, s, kg/m², kg/kg and W/m². Heat enters the pavement.
pub(crate) const FREEZE: f64 = 334000.;
const CP: f64 = 1005.;
const SIGMA: f64 = 5.670374419e-8;
pub(crate) const LV: f64 = 2.50e6;

pub(crate) struct SnowProperties {
    pub alb: f64,
    pub density: f64,
    pub resistance: f64,
}

/// Override individual laws in a research build. The model identifier is
/// mandatory because it also controls compatibility of restart states.
pub(crate) trait Processes {
    const VERSION: &'static str;

    /// Snow water equivalent and age (s) to albedo, kg/m³ and m² K/W.
    fn snow_properties(snow: f64, age: f64, albedo: f64) -> SnowProperties {
        let coverage = (snow / 2.).min(1.);
        let alb = albedo + coverage * (0.55 + 0.25 * (-age / 172800.).exp() - albedo);
        let density = 100. + 250. * (1. - (-age / 172800.).exp());
        let resistance = snow / density / (0.08 + 0.0004 * density);

        SnowProperties {
            alb,
            density,
            resistance,
        }
    }

    /// Turbulent heat transfer coefficient (W/m²/K).
    fn exchange(air: f64, skin: f64, p: f64, wind: f64, rough: f64) -> f64 {
        let speed = wind.max(0.5);
        let ri = 19.62 * (air - skin) / ((air + 273.15) * speed * speed);
        let stability =
            (1. / (1. + 5. * ri.max(0.)) + (1. - 12. * ri.min(0.)).sqrt() - 1.).clamp(0.2, 2.);
        let density_air = p / (287.05 * (air + 273.15));
        let bulk = 0.16 / ((10. / rough).ln() * (2. / rough).ln());
        (density_air * CP * bulk * speed * stability).clamp(3., 90.)
    }

    /// Unconstrained vapour transfer in kg/m² per step. Positive for deposition.
    fn vapour(h: f64, q: f64, skin: f64, p: f64, dt: f64) -> f64 {
        h / CP * (q - Self::sat(skin, p)) * dt
    }

    /// Net radiation and negative skin derivative for the linearized boundary.
    fn radiation(skin: f64, alb: f64, emis: f64, sw: f64, lw: f64) -> (f64, f64) {
        let tk = skin + 273.15;
        (
            (1. - alb) * sw + emis * (lw - SIGMA * tk.powi(4)),
            4. * emis * SIGMA * tk.powi(3),
        )
    }

    fn precipitation_heat(rain: f64, solid: f64, wet_bulb: f64, dt: f64) -> f64 {
        (4180. * rain * wet_bulb + 2100. * solid * wet_bulb.min(0.)) / dt
    }
    fn traffic_heat(vehicles: f64) -> f64 {
        vehicles * 12.
    }
    fn underside(deck: f64, air: f64, d: f64) -> f64 {
        deck * 8. * (air - d)
    }

    /// Requested film losses in kg/m² per step. The solver limits withdrawals.
    fn drainage(before: f64, retain: f64, dt: f64) -> f64 {
        ((before - retain).max(0.) * (1. - (-dt / 180.).exp())) + (before - 3.).max(0.)
    }
    fn spray(vehicles: f64, before: f64, dt: f64) -> f64 {
        vehicles * dt * before / 1200.
    }
    fn salt_loss(salt: f64, before: f64, loss: f64) -> f64 {
        if before > 0. {
            salt * (loss / before).clamp(0., 1.)
        } else {
            0.
        }
    }

    fn sat(t: f64, p: f64) -> f64 {
        let e = 611.2 * (17.67 * t / (243.5 + t)).exp();
        0.622 * e / (p - 0.378 * e)
    }
    fn freezing(w: f64, s: f64) -> f64 {
        if s <= 0. {
            0.
        } else {
            -(63.65 * s / w.max(1e-12)).min(21.1)
        }
    }
    fn adjust(t: f64, c: f64, water: f64, solid: f64, salt: f64) -> (f64, f64) {
        // Positive transfer melts solid. A brine becomes less concentrated as it melts.
        if salt == 0. {
            let required = t * c / FREEZE;
            // While both phases coexist, energy determines mass and the phase
            // boundary fixes temperature. Subtraction here can flip its sign.
            if required > -water && required < solid {
                return (required, 0.);
            }
            let change = required.clamp(-water, solid);
            return (change, t - change * FREEZE / c);
        }
        let residual = |x: f64| t - x * FREEZE / c - Self::freezing(water + x, salt);
        if residual(-water) <= 0. {
            return (-water, t + water * FREEZE / c);
        }
        if residual(solid) >= 0. {
            return (solid, t - solid * FREEZE / c);
        }
        let (mut lo, mut hi) = (-water, solid);
        for _ in 0..48 {
            let mid = (lo + hi) * 0.5;
            if residual(mid) > 0. {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        let change = 0.5 * (lo + hi);
        (change, t - change * FREEZE / c)
    }
}

pub(crate) struct Reference;
impl Processes for Reference {
    const VERSION: &'static str = "column-2";
}

pub(crate) type Active = Reference;

#[cfg(test)]
mod tests {
    use super::{FREEZE, Processes, Reference, SIGMA};
    use crate::column::{OUTPUT, Run, STATE};

    #[test]
    fn radiative_tangent_and_vapour_equilibrium() {
        for t in [-20.0_f64, 0., 35.] {
            let lw = SIGMA * (t + 273.15).powi(4);
            let net = |skin| Reference::radiation(skin, 0.2, 0.95, 500., lw);
            let (flux, slope) = net(t);
            assert_eq!(flux, 400.);
            let h = 1e-3;
            let derivative = (net(t + h).0 - net(t - h).0) / (2. * h);
            assert!((slope + derivative).abs() < 1e-8);
            let q = Reference::sat(t, 85000.);
            assert_eq!(Reference::vapour(10., q, t, 85000., 60.), 0.);
        }
    }

    #[test]
    fn fresh_water_equilibrium_is_exact_only_while_energy_allows_it() {
        let c = 50_000.;
        for t in [-0.037, -0.001, 0., 0.001, 0.037] {
            let (change, temp) = Reference::adjust(t, c, 1., 1., 0.);
            assert_eq!(temp.to_bits(), 0.0_f64.to_bits());
            assert!((c * t - change * FREEZE).abs() < 1e-10);
        }
        for t in [-1e-16, 1e-16] {
            let (_, temp) = Reference::adjust(t, c, 0., 0., 0.);
            assert_eq!(temp, t);
        }
        for t in [-2.0_f64, 2.] {
            let (change, temp) = Reference::adjust(t, c, 0.1, 0.1, 0.);
            assert_eq!(change, t.signum() * 0.1);
            assert_eq!(temp, t - change * FREEZE / c);
        }
    }

    #[test]
    fn snow_ages_and_brine_equilibrates() {
        let fresh = Reference::snow_properties(2., 0., 0.15);
        let old = Reference::snow_properties(2., 172800., 0.15);
        assert_eq!(fresh.alb, 0.8);
        assert!(
            old.alb < fresh.alb && old.density > fresh.density && old.resistance < fresh.resistance
        );
        assert_eq!(Reference::freezing(0., 0.01), -21.1);
        let (change, final_temp) = Reference::adjust(-2., 50000., 1., 0., 0.01);
        assert!(change > -1. && change < 0.);
        assert_eq!(final_temp, -2. - change * FREEZE / 50000.);
        assert!((final_temp - Reference::freezing(1. + change, 0.01)).abs() < 1e-12);
    }

    struct NoTrafficHeat;
    impl Processes for NoTrafficHeat {
        const VERSION: &'static str = "test-no-traffic-heat";
        fn traffic_heat(_: f64) -> f64 {
            0.
        }
    }

    fn trial<P: Processes>() -> [f64; OUTPUT] {
        let mut state = [0.; STATE];
        let mut out = [0.; OUTPUT];
        let weather = [
            0.,
            Reference::sat(0., 100000.),
            100000.,
            2.,
            0.,
            0.,
            0.,
            0.,
            SIGMA * 273.15_f64.powi(4),
            0.,
            1.,
        ];
        let material = [
            50000., 100000., 200000., 400000., 10., 5., 2., 0.95, 0.15, 0.01, 0.5, 0., 1.,
        ];
        let run = Run {
            dt: 60,
            stride: 1,
            schedule: &[0., 0.],
        };
        assert!(run.advance::<P>(&mut state, &weather.repeat(2), &[1.], &material, &mut out));
        out
    }

    #[test]
    fn one_law_can_change_without_replacing_the_integrator() {
        let heated = trial::<Reference>();
        let cold = trial::<NoTrafficHeat>();
        assert_ne!(Reference::VERSION, NoTrafficHeat::VERSION);
        assert_eq!(heated[16], 12.);
        assert_eq!(cold[16], 0.);
        assert_eq!(heated[12..16], cold[12..16]);
        assert!((heated[0] - cold[0] - 12. * 60. / 50000.).abs() < 1e-12);
        for result in [cold, heated] {
            assert!(result[26] < 1e-5 && result[27] < 1e-10 && result[28] < 1e-12);
        }
    }
}
