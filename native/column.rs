//! SI units. Temperatures relative to 273.15 K, fluxes positive into the road.
const FREEZE: f64 = 334000.;
const CP: f64 = 1005.;
const SIGMA: f64 = 5.670374419e-8;
const LV: f64 = 2.50e6;
pub const STATE: usize = 11;
pub const MET: usize = 11;
pub const MATERIAL: usize = 13;
pub const OUTPUT: usize = 32;

/// Heat entering each control volume through the two faces, W/m².
/// Top and bottom boundary fluxes are positive into the pavement.
fn conduction<const N: usize>(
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
fn adjust(t: f64, c: f64, water: f64, solid: f64, salt: f64) -> f64 {
    // Positive transfer melts solid. A brine becomes less concentrated as it melts.
    if salt == 0. {
        return (t * c / FREEZE).clamp(-water, solid);
    }
    let residual = |x: f64| t - x * FREEZE / c - freezing(water + x, salt);
    if residual(-water) <= 0. {
        return -water;
    }
    if residual(solid) >= 0. {
        return solid;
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
    0.5 * (lo + hi)
}
fn remove(store: &mut f64, amount: f64) -> f64 {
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
    pub fn advance(
        &self,
        state: &mut [f64],
        met: &[f64],
        sun: &[f64],
        mat: &[f64],
        out: &mut [f64],
    ) {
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
            let coverage = (snow / 2.).min(1.);
            let alb = albedo + coverage * (0.55 + 0.25 * (-age / 172800.).exp() - albedo);
            let density = 100. + 250. * (1. - (-age / 172800.).exp());
            let resistance = snow / density / (0.08 + 0.0004 * density);
            let previous_skin = skin;
            let tk = skin + 273.15;
            let speed = wind.max(0.5);
            let ri = 19.62 * (air - skin) / ((air + 273.15) * speed * speed);
            let stability =
                (1. / (1. + 5. * ri.max(0.)) + (1. - 12. * ri.min(0.)).sqrt() - 1.).clamp(0.2, 2.);
            let density_air = p / (287.05 * (air + 273.15));
            let bulk = 0.16 / ((10. / rough).ln() * (2. / rough).ln());
            let h = (density_air * CP * bulk * speed * stability).clamp(3., 90.);
            let raw = h / CP * (q - sat(skin, p)) * dt;
            let mut vapour = raw;
            let mut frost = 0.;
            let mut sub = 0.;
            if raw < 0. {
                let mut demand = -raw;
                demand -= remove(&mut snow, demand);
                sub = -raw - demand;
                demand -= remove(&mut w, demand);
                let loss = remove(&mut f, demand);
                sub += loss + remove(&mut i, demand - loss);
                vapour = -sub - (old_water + rain - w);
            } else if skin < freezing(w, salt) {
                frost = raw;
                f += frost;
            } else {
                w += raw;
            }
            let latent = (LV * vapour + FREEZE * (frost - sub)) / dt;
            let precip = (4180. * rain * wet_bulb + 2100. * solid * wet_bulb.min(0.)) / dt;
            let radiation = (1. - alb) * sw + emis * (lw - SIGMA * tk.powi(4));
            let traffic_heat = vehicles * 12.;
            let external = radiation + h * (air - skin) + latent + precip + traffic_heat;
            let slope = h + 4. * emis * SIGMA * tk.powi(3);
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
            let underside = deck * 8. * (air - d);
            let gain = conduction([t, a, b, d], &[g1, g2, g3], flux, underside);
            a += dt * gain[1] / ca;
            b += dt * gain[2] / cb;
            d += dt * gain[3] / cd;
            t += (dt * gain[0] - surface_melt * FREEZE) / ct;
            let phase = adjust(t, ct, w, i + f + snow, salt);
            if phase < 0. {
                w += phase;
                i -= phase;
            } else {
                let ice = remove(&mut i, phase);
                let deposition = remove(&mut f, phase - ice);
                remove(&mut snow, phase - ice - deposition);
                w += phase;
            }
            t -= phase * FREEZE / ct;
            skin = if snow > 0. { top } else { t };
            let before = w;
            let runoff = remove(
                &mut w,
                ((before - retain).max(0.) * (1. - (-dt / 180.).exp())) + (before - 3.).max(0.),
            );
            let spray = remove(&mut w, vehicles * dt * before / 1200.);
            let salt_loss = if before > 0. {
                salt * ((runoff + spray) / before).clamp(0., 1.)
            } else {
                0.
            };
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
                radiation + 4. * emis * SIGMA * tk.powi(3) * (previous_skin - top),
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
                acc[30] = freezing(w, salt);
                acc[31] = density;
                let pos = k / self.stride * OUTPUT;
                out[pos..pos + OUTPUT].copy_from_slice(&acc);
                acc.fill(0.);
            }
        }
        state.copy_from_slice(&[t, a, b, d, w, i, f, snow, salt, age, skin]);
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
