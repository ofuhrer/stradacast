//! SI units. Temperatures relative to 273.15 K, fluxes positive into the road.
use crate::processes::{FREEZE, LV, Processes, SnowProperties};
pub const STATE: usize = 11;
pub const MET: usize = 11;
pub const MATERIAL: usize = 13;
pub const OUTPUT: usize = 49;

/// Heat entering each control volume through the two faces, W/m².
/// Top and bottom boundary fluxes are positive into the pavement.
pub(crate) fn conduction<const N: usize>(
    temperature: [f64; N],
    conductances: &[f64],
    upper: f64,
    lower: f64,
) -> [f64; N] {
    assert_eq!(conductances.len() + 1, N);
    let mut gain = [0.; N];
    let mut incoming = upper;
    for k in 0..N - 1 {
        let from_below = conductances[k] * (temperature[k + 1] - temperature[k]);
        gain[k] = incoming + from_below;
        incoming = -from_below;
    }
    gain[N - 1] = incoming + lower;
    gain
}

pub(crate) fn remove(store: &mut f64, amount: f64) -> f64 {
    let used = amount.max(0.).min(*store);
    *store -= used;
    used
}
pub struct Run<'a> {
    pub dt: usize,
    pub stride: usize,
    pub schedule: &'a [f64],
    pub untreated: bool,
    pub adaptive: bool,
    pub fields: Option<&'a [usize]>,
}

impl Run<'_> {
    pub fn advance<P: Processes>(
        &self,
        state: &mut [f64],
        met: &[f64],
        sun: &[f64],
        mat: &[f64],
        out: &mut [f64],
    ) -> bool {
        // The standard solver always has minute steps and no maintenance.
        // Select once per trajectory so the compiler can fold the clock and
        // remove brine bisection for untreated runs. Keep one integrator.
        if self.dt == 60 && state[8].to_bits() == 0 && self.untreated {
            self.integrate::<P, true>(state, met, sun, mat, out)
        } else {
            self.integrate::<P, false>(state, met, sun, mat, out)
        }
    }

    fn integrate<P: Processes, const STANDARD: bool>(
        &self,
        state: &mut [f64],
        met: &[f64],
        sun: &[f64],
        mat: &[f64],
        out: &mut [f64],
    ) -> bool {
        let nominal = if STANDARD { 60 } else { self.dt };
        let times = out.len() / self.fields.map_or(OUTPUT, <[usize]>::len);
        let [
            mut t,
            mut a,
            mut b,
            mut d,
            mut w,
            mut i,
            mut f,
            mut snow,
            mut salt,
            mut age,
            mut skin,
        ] = <[f64; STATE]>::try_from(&*state).unwrap();
        let [
            ct,
            ca,
            cb,
            cd,
            g1,
            g2,
            g3,
            emis,
            albedo,
            rough,
            retain,
            deck,
            traffic,
        ] = <[f64; MATERIAL]>::try_from(mat).unwrap();
        let mut acc = [0.0_f64; OUTPUT];
        let bulk = P::neutral_bulk(rough, 0.001);
        let full_drain = P::drainage_fraction(nominal as f64);
        let fine_drain = P::drainage_fraction(5.);
        let full_weight = 1. / self.stride as f64;
        let fine_weight = 5. / (nominal * self.stride) as f64;
        let interval = nominal * self.stride;
        let mut next_output = interval;
        let mut elapsed = 0;
        // The radiation input is piecewise constant in five-minute bins.
        // Probe a new bin at fine resolution. A rapid skin response (half
        // the cold eligibility margin) suspends coarsening for one minute
        // after the latest jump. Reset at the next hourly forcing boundary
        // so an hourly restart needs no extra state and probes again.
        let mut fine_until = 0;
        while elapsed < self.schedule.len() / 2 * nominal {
            let k = elapsed / nominal;
            let j = (elapsed / 3600) * MET;
            let next = &met[j + MET..j + 2 * MET];
            let offset = elapsed % nominal;
            let left = nominal - offset;
            let refine = snow > 0. || next[5] > 0.;
            let seconds = if !refine {
                left
            } else if STANDARD
                && self.adaptive
                && elapsed >= fine_until
                && !elapsed.is_multiple_of(300)
                && next[4] == 0.
                && w == 0.
                && t < -0.5
                && skin < -0.5
            {
                // Cold, dry snow. Re-evaluate after each substep and never
                // cross the original minute, even when the regime changes.
                left.min(if t < -2. && skin < -2. { 30 } else { 15 })
            } else {
                left.min(5)
            };
            let dt = seconds as f64;
            let per_hour = 3600. / dt;
            // Actions are instantaneous at the start of each nominal step.
            let act = if !STANDARD && offset == 0 {
                &self.schedule[2 * k..2 * k + 2]
            } else {
                &[0., 0.][..]
            };
            let alpha = if STANDARD && (seconds == 60 || seconds == 5) {
                // Aligned minute steps or five-second snow substeps.
                let hour = elapsed % 3600;
                if seconds == 60 {
                    ((hour / 60) as f64 + 0.5) / 60.
                } else {
                    ((hour / 5) as f64 + 0.5) / 720.
                }
            } else if !elapsed.is_multiple_of(seconds) || !3600usize.is_multiple_of(seconds) {
                ((elapsed % 3600) as f64 + 0.5 * dt) / 3600.
            } else {
                let count = 3600 / seconds;
                (((elapsed % 3600) / seconds) as f64 + 0.5) / count as f64
            };
            elapsed += seconds;
            let at = |idx: usize| met[j + idx] * (1. - alpha) + next[idx] * alpha;
            let (air, q, p, wind) = (at(0), at(1), at(2), at(3));
            let (rain, solid) = (next[4] / per_hour, next[5] / per_hour);
            let sw = next[6] * sun[k * nominal / 300] + next[7];
            let lw = next[8];
            let wet_bulb = at(9);
            let vehicles = traffic * next[10];
            let initial_water = w + i + f + snow;
            let initial_salt = salt;
            let initial_energy = t * ct + a * ca + b * cb + d * cd;
            let ploughed = snow * act[1];
            snow -= ploughed;
            salt += act[0];
            let old_water = w;
            w += rain;
            let input_heat = P::precipitation_heat(rain, solid, wet_bulb, dt);
            // Incoming fresh snow first exchanges heat with exposed warm pavement.
            // The brine equilibrium below then accounts for any salt on the road.
            let warm = solid > 0. && t > 0. && snow == 0. && i == 0. && f == 0.;
            let mut arrival = 0.;
            if warm {
                let hit = crate::snowcontact::equilibrate(t, ct, input_heat * dt, solid, w);
                arrival = hit.phase;
                t = hit.temperature;
                skin = t;
                w += arrival;
                i += (-arrival).max(0.);
                acc[45] += solid;
                acc[46] += arrival.max(0.);
                acc[47] += (-arrival).max(0.);
            }
            let prepaid = if warm { input_heat } else { 0. };
            if solid > 0. {
                age *= snow / (snow + solid);
            }
            snow += solid - arrival.max(0.);
            age = if snow > 0. { age + dt } else { 0. };
            let SnowProperties { alb, density } = P::snow_properties(snow, age, albedo);
            let previous_skin = skin;
            let h = P::exchange(air, skin, p, wind, bulk);
            let raw = P::vapour(h, q, skin, p, dt);
            let mut vapour = raw;
            let mut frost = 0.;
            let mut sub = 0.;
            // Evaporation demand cannot draw from an empty column. Still
            // resolve deposition, including on a dry salted surface.
            if raw < 0. && initial_water == 0. && rain == 0. && solid == 0. && raw.is_finite() {
                vapour = -0.;
            } else if raw < 0. {
                let losses = {
                    // Snow left after contact is at or below freezing. A
                    // positive skin can only supply evaporation from liquid.
                    if snow > 0. && skin > 0. {
                        return false;
                    }
                    let mut loss = crate::melt::drying(-raw, snow, w, i, f, density, retain);
                    if arrival > 0. && t > 0. {
                        let interface = -P::vapour(h, q, 0., p, dt);
                        let extra = crate::snowcontact::mobile(
                            arrival,
                            ct * t,
                            loss.water,
                            -raw,
                            interface,
                        )
                        .min((w - loss.water).max(0.));
                        loss.water = (loss.water + extra).min(w);
                        acc[48] += extra;
                    }
                    loss
                };
                acc[39] += losses.water;
                acc[40] += losses.snow;
                acc[41] += losses.ice;
                acc[42] += losses.frost;
                snow -= losses.snow;
                w -= losses.water;
                i -= losses.ice;
                f -= losses.frost;
                sub = losses.snow + losses.ice + losses.frost;
                vapour = -sub - losses.water;
            } else if skin < P::freezing(w, salt) {
                acc[44] += raw;
                frost = raw;
                f += frost;
            } else {
                acc[43] += raw;
                w += raw;
            }
            let latent = (LV * vapour + FREEZE * (frost - sub)) / dt;
            let precip = input_heat - prepaid;
            let alb = if snow == 0. { albedo } else { alb };
            let (mut radiation, radiative_slope) = P::radiation(skin, alb, emis, sw, lw);
            let potential = P::traffic_heat(traffic * next[10].max(0.5));
            let contact = potential * 0.5;
            let open = crate::contact::distribute(potential, contact, 0., density, i + f, retain);
            let (heat, traffic_heat);
            let slope = h + radiative_slope;
            // Area-mean atmospheric forcing with a common linearization.
            let (snow_top, top, flux, surface_melt) = if snow > 0. {
                // Recompute after sublimation. Hold the local atmospheric
                // linearization and resistance fixed for this melt interval.
                let footprint = crate::melt::Footprint::new(snow, density, retain, true);
                let local_r = P::snow_resistance(snow, density) / footprint.area;
                let air_flux = radiation + h * (air - skin) + latent + precip;
                let at_zero = air_flux + slope * skin + potential - 0.5 * contact;
                let candidate = (t + local_r * at_zero) / (1. + local_r * slope);
                let cap = candidate.min(0.);
                let dose = if candidate > 0. && local_r > 0. {
                    (at_zero + t / local_r).max(0.) * dt / FREEZE
                } else {
                    0.
                };
                let period = footprint.integrate(snow, dose);
                let top = t + period.area * (cap - t);
                heat = crate::melt::heat(&open, period.area, potential, contact);
                traffic_heat = potential - heat.untapped;
                // Restore the substrate albedo for the snow-free time.
                let recovered = period.clear * (alb - albedo) * sw;
                radiation += recovered;
                let flux = air_flux + recovered + slope * (skin - top) + traffic_heat;
                snow -= period.melted;
                (cap, top, flux, period.melted)
            } else {
                heat = open;
                traffic_heat = potential - heat.untapped;
                let external = radiation + h * (air - skin) + latent + precip + traffic_heat;
                (t, t, external + slope * (skin - t), 0.)
            };
            w += surface_melt;
            let underside = P::underside(deck, air, d);
            let gain = conduction([t, a, b, d], &[g1, g2, g3], flux, underside);
            a += dt * gain[1] / ca;
            b += dt * gain[2] / cb;
            d += dt * gain[3] / cd;
            t += (dt * gain[0] - surface_melt * FREEZE) / ct;
            let (phase, equilibrium) =
                P::adjust(t, ct, w, i + f + snow, if STANDARD { 0. } else { salt });
            if phase < 0. {
                w += phase;
                i -= phase;
            } else if phase > 0. && phase == i + f + snow {
                // adjust() already charged the latent heat for the entire
                // inventory. Ordered subtractions can leave a tiny snow
                // residue on positive pavement and block the next contact.
                w += phase;
                i = 0.;
                f = 0.;
                snow = 0.;
            } else if phase != 0. {
                let ice = remove(&mut i, phase);
                let deposition = remove(&mut f, phase - ice);
                remove(&mut snow, phase - ice - deposition);
                w += phase;
            }
            t = equilibrium;
            let before = w;
            let drain = if seconds == nominal {
                full_drain
            } else if seconds == 5 {
                fine_drain
            } else {
                P::drainage_fraction(dt)
            };
            let runoff = remove(&mut w, P::drainage(before, retain, drain));
            let spray = remove(&mut w, P::spray(vehicles, before, dt));
            let exposure = vehicles * dt / 3600.;
            let (export, packed) = crate::depletion::wear(
                &mut snow, &mut i, &mut f, density, retain, 3, exposure, true,
            );
            let remaining = crate::melt::Footprint::new(snow, density, retain, true).area;
            skin = t + remaining * (snow_top - t);
            if STANDARD && self.adaptive && refine && (skin - previous_skin).abs() > 0.25 {
                fine_until = (elapsed + 60).min(elapsed.div_ceil(3600) * 3600);
            }
            if snow == 0. {
                age = 0.;
            }
            acc[32] += export;
            acc[33] += packed;
            let weight = if seconds == nominal {
                full_weight
            } else if seconds == 5 {
                fine_weight
            } else {
                dt / (self.stride * nominal) as f64
            };
            acc[34] += weight * heat.bare;
            acc[35] += weight * heat.snow;
            acc[36] += weight * heat.ice;
            acc[37] += weight * heat.untapped;
            acc[38] += surface_melt;
            // Report contact heat and phase once in the full-step ledger.
            // They have already been applied before the flux integration.
            let flux = flux + prepaid;
            let net_melt = phase + surface_melt + arrival;
            let salt_loss = if STANDARD {
                0.
            } else {
                P::salt_loss(salt, before, runoff + spray)
            };
            salt -= salt_loss;
            let mass_error = (w + i + f + snow - initial_water - rain - solid - vapour
                + ploughed
                + runoff
                + spray
                + export)
                .abs();
            let salt_error = (salt - initial_salt - act[0] + salt_loss).abs();
            let energy_error =
                (t * ct + a * ca + b * cb + d * cd - initial_energy - (flux + underside) * dt
                    + net_melt * FREEZE)
                    .abs();
            for (slot, value) in acc[11..18].iter_mut().zip([
                flux,
                radiation + radiative_slope * (previous_skin - top),
                h * (air - top),
                latent,
                input_heat,
                traffic_heat,
                underside,
            ]) {
                *slot += weight * value;
            }
            for (slot, value) in acc[18..26].iter_mut().zip([
                rain + solid,
                vapour,
                runoff,
                spray,
                ploughed,
                act[0],
                salt_loss,
                net_melt,
            ]) {
                *slot += value;
            }
            acc[26] = acc[26].max(energy_error);
            acc[27] = acc[27].max(mass_error);
            acc[28] = acc[28].max(salt_error);
            let flags = u8::from((phase < -1e-10 || arrival < -1e-10) && old_water > 1e-8)
                | (u8::from(frost > 1e-9) << 1)
                | (u8::from((phase < -1e-10 || arrival < -1e-10) && rain > 1e-9) << 2)
                | (u8::from(solid > 1e-9) << 3);
            acc[29] = ((acc[29] as u8) | flags) as f64;
            if elapsed == next_output {
                next_output += interval;
                acc[..STATE].copy_from_slice(&[t, a, b, d, w, i, f, snow, salt, age, skin]);
                acc[30] = P::freezing(w, salt);
                acc[31] = density;
                // Check the entire row while it is still contiguous. Each field's
                // time series then occupies one contiguous slice for readers.
                if !crate::valid_output(&acc) {
                    return false;
                }
                let pos = k / self.stride;
                if let Some(fields) = self.fields {
                    for (field, &source) in fields.iter().enumerate() {
                        out[field * times + pos] = acc[source];
                    }
                } else {
                    for (field, value) in acc.iter().enumerate() {
                        out[field * times + pos] = *value;
                    }
                }
                acc.fill(0.);
            }
        }
        state.copy_from_slice(&[t, a, b, d, w, i, f, snow, salt, age, skin]);
        true
    }
}

#[cfg(test)]
mod tests {
    use super::conduction;
    use std::f64::consts::PI;

    // Insulated unit slab, unit diffusivity, T(z,t)=cos(pi*z)*exp(-pi²*t).
    // Compare against exact volume averages. dt/dz² is fixed at 1/8.
    fn slab_error<const N: usize>() -> f64 {
        let dz = 1. / N as f64;
        let dt = dz * dz / 8.;
        let steps = N * N;
        let initial: [f64; N] = std::array::from_fn(|i| {
            let left = PI * dz * i as f64;
            ((left + PI * dz).sin() - left.sin()) / (PI * dz)
        });
        let mut state = initial;
        let conductances = vec![1. / dz; N - 1];
        for _ in 0..steps {
            let gain = conduction(state, &conductances, 0., 0.);
            for i in 0..N {
                state[i] += dt * gain[i] / dz;
            }
        }
        assert!(state.iter().sum::<f64>().abs() < 1e-11);
        let decay = (-PI * PI * steps as f64 * dt).exp();
        (0..N)
            .map(|i| (state[i] - initial[i] * decay).abs())
            .fold(0.0, f64::max)
    }

    #[test]
    fn insulated_slab_refinement() {
        let errors = [
            slab_error::<4>(),
            slab_error::<8>(),
            slab_error::<16>(),
            slab_error::<32>(),
        ];
        eprintln!("slab max errors {errors:?}");
        for p in errors.windows(2) {
            assert!(p[0] / p[1] > 3.0 && p[0] / p[1] < 5.0);
        }
    }

    #[test]
    fn steady_heterogeneous_layers() {
        // A 4 W/m² flux through three dissimilar interfaces.
        assert_eq!(
            conduction([7., 3., 1., 0.], &[1., 2., 4.], 4., -4.),
            [0.; 4]
        );
    }
}
