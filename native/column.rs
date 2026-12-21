//! SI units. Temperatures relative to 273.15 K, fluxes positive into the road.
use crate::processes::{FREEZE, LV, Processes, SnowProperties};
pub const STATE: usize = 11;
pub const MET: usize = 11;
pub const MATERIAL: usize = 13;
pub const OUTPUT: usize = 32;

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
        let times = out.len() / OUTPUT;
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
        let dt = self.dt as f64;
        let per_hour = 3600 / self.dt;
        let mut acc = [0.0_f64; OUTPUT];
        for (k, act) in self.schedule.chunks_exact(2).enumerate() {
            let j = (k / per_hour) * MET;
            let alpha = ((k % per_hour) as f64 + 0.5) / per_hour as f64;
            let next = &met[j + MET..j + 2 * MET];
            let at = |idx: usize| met[j + idx] * (1. - alpha) + next[idx] * alpha;
            let (air, q, p, wind) = (at(0), at(1), at(2), at(3));
            let (rain, solid) = (next[4] / per_hour as f64, next[5] / per_hour as f64);
            let sw = next[6] * sun[k * self.dt / 300] + next[7];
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
            if solid > 0. {
                age *= snow / (snow + solid);
            }
            snow += solid;
            age = if snow > 0. { age + dt } else { 0. };
            let SnowProperties {
                alb,
                density,
                resistance,
            } = P::snow_properties(snow, age, albedo);
            let previous_skin = skin;
            let h = P::exchange(air, skin, p, wind, rough);
            let raw = P::vapour(h, q, skin, p, dt);
            let mut vapour = raw;
            let mut frost = 0.;
            let mut sub = 0.;
            // Evaporation demand cannot draw from an empty column. Still
            // resolve deposition, including on a dry salted surface.
            if raw < 0. && initial_water == 0. && rain == 0. && solid == 0. && raw.is_finite() {
                vapour = -0.;
            } else if raw < 0. {
                let mut demand = -raw;
                demand -= remove(&mut snow, demand);
                sub = -raw - demand;
                demand -= remove(&mut w, demand);
                let loss = remove(&mut f, demand);
                sub += loss + remove(&mut i, demand - loss);
                vapour = -sub - (old_water + rain - w);
            } else if skin < P::freezing(w, salt) {
                frost = raw;
                f += frost;
            } else {
                w += raw;
            }
            let latent = (LV * vapour + FREEZE * (frost - sub)) / dt;
            let precip = P::precipitation_heat(rain, solid, wet_bulb, dt);
            let (radiation, radiative_slope) = P::radiation(skin, alb, emis, sw, lw);
            let traffic_heat = P::traffic_heat(vehicles);
            let external = radiation + h * (air - skin) + latent + precip + traffic_heat;
            let slope = h + radiative_slope;
            let candidate =
                (t + resistance * (external + slope * skin)) / (1. + resistance * slope);
            let top = if snow > 0. { candidate.min(0.) } else { t };
            let flux = external + slope * (skin - top);
            let surface_melt = if snow > 0. && resistance > 0. && candidate > 0. {
                remove(&mut snow, (flux + t / resistance) * dt / FREEZE)
            } else {
                0.
            };
            w += surface_melt;
            let underside = P::underside(deck, air, d);
            let gain = conduction([t, a, b, d], &[g1, g2, g3], flux, underside);
            a += dt * gain[1] / ca;
            b += dt * gain[2] / cb;
            d += dt * gain[3] / cd;
            t += (dt * gain[0] - surface_melt * FREEZE) / ct;
            let (phase, equilibrium) = P::adjust(t, ct, w, i + f + snow, salt);
            if phase < 0. {
                w += phase;
                i -= phase;
            } else if phase != 0. {
                let ice = remove(&mut i, phase);
                let deposition = remove(&mut f, phase - ice);
                remove(&mut snow, phase - ice - deposition);
                w += phase;
            }
            t = equilibrium;
            skin = if snow > 0. { top } else { t };
            let before = w;
            let runoff = remove(&mut w, P::drainage(before, retain, dt));
            let spray = remove(&mut w, P::spray(vehicles, before, dt));
            let salt_loss = P::salt_loss(salt, before, runoff + spray);
            salt -= salt_loss;
            let mass_error = (w + i + f + snow - initial_water - rain - solid - vapour
                + ploughed
                + runoff
                + spray)
                .abs();
            let salt_error = (salt - initial_salt - act[0] + salt_loss).abs();
            let energy_error =
                (t * ct + a * ca + b * cb + d * cd - initial_energy - (flux + underside) * dt
                    + (phase + surface_melt) * FREEZE)
                    .abs();
            let weight = 1. / self.stride as f64;
            for (slot, value) in acc[11..18].iter_mut().zip([
                flux,
                radiation + radiative_slope * (previous_skin - top),
                h * (air - top),
                latent,
                precip,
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
                phase + surface_melt,
            ]) {
                *slot += value;
            }
            acc[26] = acc[26].max(energy_error);
            acc[27] = acc[27].max(mass_error);
            acc[28] = acc[28].max(salt_error);
            let flags = u8::from(phase < -1e-10 && old_water > 1e-8)
                | (u8::from(frost > 1e-9) << 1)
                | (u8::from(phase < -1e-10 && rain > 1e-9) << 2)
                | (u8::from(solid > 1e-9) << 3);
            acc[29] = ((acc[29] as u8) | flags) as f64;
            if (k + 1) % self.stride == 0 {
                acc[..STATE].copy_from_slice(&[t, a, b, d, w, i, f, snow, salt, age, skin]);
                acc[30] = P::freezing(w, salt);
                acc[31] = density;
                // Check the entire row while it is still contiguous. Each field's
                // time series then occupies one contiguous slice for readers.
                if !crate::valid_output(&acc) {
                    return false;
                }
                let pos = k / self.stride;
                for (field, value) in acc.iter().enumerate() {
                    out[field * times + pos] = *value;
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
