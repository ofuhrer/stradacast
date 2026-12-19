# Finding independent road observations

Source review on 19 December 2026 for VER-01. No candidate below establishes an eligible Swiss or Liechtenstein forecast–observation pair. Keep this work outside the installed package. The [frozen protocol](../verification/PROTOCOL.md) governs admission and scoring.

## Establish which pavement a station measures

Use the provider's station identifier, installation dates and sensor drawings to establish the physical target. A point next to parallel lanes, a ramp or a bridge can plausibly match several different road samples.

* For Swiss national roads, [ASTRA 86211, 2014 edition, §4.1, p. 11](https://www.astra.admin.ch/dam/de/sd-web/UlBi9tLiYJ5S/astra_86211_entscheidungsfindungundauswertungbeiwinterdiensteins.pdf#page=11) describes two arrangements. ASTRA worked with MeteoSwiss on stations transmitting to MeteoSwiss and with the relevant territorial unit (Gebietseinheit) on stations for local operations. Start with the corresponding pair of organisations. Confirm today's custodian and the installation history for each period. The document describes responsibilities in 2014 and supplies no site crosswalk.
* For cantonal roads, [Zürich's BSA inventory](https://geolion.zh.ch/geodatensatz/3511.html) lists road weather stations and cameras among other equipment. Use it to identify possible assets. Obtain the dated link between the asset, the sensor channel and the measured lane separately.

Request the as-built drawing, direction, lane, structure, sensor depth and footprint, replacement dates, reporting interval, quality codes and permitted uses. Establish rights for internal evaluation, aggregate publication and redistribution separately. Preserve unknowns and exclude unresolved installations. [SwissMetNet checks](atmosphere.md) can diagnose forcing errors. A nearby air temperature cannot establish surface ice.

## Reconstruct maintenance before assigning scenarios

[ASTRA 86211, §8.2, p. 26](https://www.astra.admin.ch/dam/de/sd-web/UlBi9tLiYJ5S/astra_86211_entscheidungsfindungundauswertungbeiwinterdiensteins.pdf#page=26) describes reports for individual deployments by both staff and contractors. Ask the territorial unit whether executed passes were retained with timestamps, direction, route, spreader state, dose and plough position. A planned route or a district salt total cannot locate an intervention at the sensor.

In Liechtenstein, the [Office of Civil Engineering and Geoinformation (ATG)](https://www.llv.li/de/landesverwaltung/amt-fuer-tiefbau-und-geoinformation/infrastruktur-betrieb/betrieblicher-unterhalt/organisation-winterdienst) describes its on-call service and use of subcontractors. Check coverage of both dispatch records and contractor returns with ATG. Swiss records cannot establish local treatment.

For either country, compare a recorded pass with the sensor's carriageway and the relevant time window. Require positive evidence of untreated conditions for the primary natural scenario. An empty file, incomplete contractor coverage or an unknown vehicle position leaves treatment unknown. Historical actions serve only to classify evaluation cases after forecasts are fixed.

## Evaluate supplementary evidence

* **Mobile surveys.** [ASTRA describes infrared temperature measurements for winter service](https://www.astra.admin.ch/de/winterdienst-auf-den-nationalstrassen). Establish whether calibrated readings were archived with time, GPS, direction, viewing geometry and the position of the sensor relative to the spreader. Audit agreement with fixed probes on matched surfaces. Report vehicle runs separately because operators select routes and times in response to conditions.
* **Cameras.** [ASTRA describes traffic monitoring by camera](https://blog.astra.admin.ch/verkehrsmanagement-einsatz-hinter-den-kulissen/). This review found no confirmed, reusable image history matched to the candidate road samples. If an archive becomes available, verify capture times, usage rights, lane visibility and changes in view. Have independent reviewers label visible snow cover without seeing forecasts. Mark obstructed or ambiguous frames unknown. A clear-looking image cannot rule out transparent ice.
* **International data.** [Fintraffic documents station history, weather cameras and maintenance tracking](https://www.digitraffic.fi/en/road-traffic/). The [sensor catalogue](https://tie.digitraffic.fi/api/weather/v1/sensors) returned 148 sensor definitions on the review date. For example, TIE_1 and TIE_2 describe separate temperature channels in °C. KELI_1 encodes a sensor fault as 0 and dry as 1. A test importer must discard the fault before constructing event indicators. The channel number alone cannot identify a lane. These examples support testing data handling outside the forecast domain. They supply no evidence for local skill.

The Finnish examples summarise selected metadata from Fintraffic / [digitraffic.fi](https://www.digitraffic.fi/en/terms-of-service/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The catalogue reported an update on 16 November 2026. No sensor readings or images were retrieved for this check.

## If matching historical cycles are incomplete

1. Establish permissions and freeze an installation register, site groups, seasons, model cycles, leads and comparison rules before inspecting target values. Plan for two complete December–February winters and one June–August summer. Preserve the protocol's independent site and time holdouts.
2. Use an external collection process to capture each selected ICON cycle while available. Preserve the exact grid, member and field definitions, availability times, input digests, road mapping and forecast version. Test replay against the original before discarding inputs. Keep missing cycles in a separate accounting of attempted runs.
3. Collect station quality flags, installation changes and actual treatment histories independently under the agreed terms. Report forecast availability before joining observations. Then [report](../verification/README.md) missing, rejected and usable pairs by site, season and target. Distinguish missing observation records from missing forecasts.
4. If either side is incomplete, retain the [experimental assessment](assessment.md). A small pilot can demonstrate matching and data handling. It cannot establish national skill.
