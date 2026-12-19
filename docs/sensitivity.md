# How road forecasts respond to six model choices

**The largest average change in the Rhine valley came from removing direct shadows.** The mean pavement temperature rose by 0.69 °C for CH1 and 0.75 °C for CH2. In the separate high-elevation study, changing the starting temperature produced the largest mean absolute change. These results describe one midday forecast. They do not measure accuracy, treatment effectiveness or winter reliability.

## Design

We used the [0.1.0rc1 source](https://github.com/ofuhrer/stradacast/tree/a94e047c3be20e0e9a20bf55f7d66cc65c41b815), column-2, forcing 2, parameter set 2, and MeteoSwiss ICON-CH1-EPS and ICON-CH2-EPS initialized on 17 December 2026 at 12 UTC. Each experiment used +1 h and +2 h, all 11 or 21 members, a dry start, the natural scenario and 60 s solver steps. We verified the original input hashes, network and simulation contract, then reproduced every supported reference pavement temperature exactly at the stored float32 precision before comparing alternatives in float64. The [results](evidence/rc1/sensitivity.json) include each reference manifest digest. Repeating the comparisons with blocks of 256 and 512 samples changed no reported count. Numerical summaries agreed within 10⁻¹².

Each sample-hour contributes equally, including short road intervals. These counts describe distinct forecast locations and times. Adjacent samples often share atmospheric inputs and are statistically dependent. No observations entered this analysis. This was an exploratory study outside the independent evaluation folds.

## Rhine valley with local exposure

The [regional network](evidence/rc1/regional.toml) spans 438–1,490 m. Of 10,175 samples, 10,131 were supported, including 258 bridge samples. We excluded 44 tunnel or covered samples. The table gives mean absolute changes in the ensemble-mean pavement temperature across 20,262 sample-hours per model. For the control comparison, the alternative is the single control trajectory.

| Change from reference | CH1 (K) | CH2 (K) |
|---|---:|---:|
| Remove height adjustment | 0.049 | 0.117 |
| Remove direct shadows | 0.690 | 0.748 |
| Apply representative traffic | 0.221 | 0.229 |
| Use heavy asphalt | 0.071 | 0.079 |
| Start at air temperature | 0.425 | 0.288 |
| Use control only | 0.239 | 0.187 |

All reference members were above zero. None of the six changes shifted the fraction below zero. The largest local warming from removing direct shadows reached 2.38 K for CH1 and 2.36 K for CH2.

## High roads under open sky

After seeing no subzero members in the valley, we selected [a second area](evidence/rc1/alpine.toml) above 1,800 m to exercise the freezing threshold. It included 2,566 supported samples up to 2,452 m, including 236 bridge samples. We excluded 21 unsupported samples. The open-sky assumption omits terrain and building shadows. This case cannot measure the impact of shading. Do not attribute differences between the two studies to elevation alone.

The first two columns show mean absolute changes in ensemble-mean temperature. The last two count the sample-hours where the fraction of members below 0 °C changed at all, out of 5,132 per model. An event here refers to a forecast threshold crossing. No road ice has been inferred.

| Change | CH1 (K) | CH2 (K) | CH1 count | CH2 count |
|---|---:|---:|---:|---:|
| Remove height adjustment | 0.157 | 0.344 | 166 | 233 |
| Apply representative traffic | 0.179 | 0.181 | 159 | 136 |
| Use heavy asphalt | 0.096 | 0.092 | 147 | 85 |
| Start at air temperature | 0.545 | 0.447 | 291 | 299 |
| Use control only | 0.197 | 0.147 | 212 | 205 |

CH1 had at least one subzero member at 227 sample-hours. Of these, 212 had members on both sides of the threshold. For CH2 the counts were 207 and 205. A control forecast gives only a yes or no answer for those cases. Independent road measurements are needed to compare probability skill.

## Reproduction

Copy either linked plan into a working directory, supply the archived raw GRIB files in its data/weather directory and prepare the corresponding network. Use the network editions in the [pilot](pilot.md). Keep each run directory immutable. The CLI prints the run path. Repeat for ch2 using its own output.

```sh
stradacast prepare --config regional.toml
stradacast forecast --config regional.toml --model ch1 --init-time 2026-12-17T12:00Z
python -m verification.sensitivity regional.toml "$RUN" --block 256
```

The [offline experiment](../verification/sensitivity.py) changes one assumption per run. Removing height adjustment sets the atmospheric elevation difference to zero and holds the original starting profile fixed. Removing direct shadows sets direct-beam horizon angles to zero with unchanged sky view, diffuse and longwave terms. Representative traffic uses the existing heat and spray assumptions. Heavy asphalt changes the named material profile where applicable and keeps the bridge deck treatment. The air start replaces the initial ground temperature in all four layers and at the surface with local ICON air temperature. It does not test a restart or a preceding cycle. The control uses member zero from the reference forecast.

Sources include MeteoSwiss and the Federal Office of Topography swisstopo. See [data attribution](../README.md) and the [independent assessment](assessment.md).
