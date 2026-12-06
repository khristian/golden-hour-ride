# Brookland to Hains Point

A 33.3 km ride from Franklin Street NE and 8th Street NE in Washington, DC: south down the Metropolitan Branch Trail and through the city to East Potomac Park, three laps of Hains Point on Ohio Drive, and back the same way. Mostly flat, with the climb back up to Brookland at the end: about 115 m of climbing in all, nowhere steeper than 7 %.

It is the course author's own ride, so it can be ridden on a trainer at the same effort. Built with `--shared-roads`, each road is drawn once:

- the way down and the way back share the road, a lane each way;
- the second and third laps lie on the first;
- a turning circle at Franklin and 8th joins the way back to the start.

On the way, the city is marked out:

- a banner and a board count the laps of Hains Point ("Lap 1 of 3" ... "Done");
- street signs stand at the main streets crossed;
- the landmarks passed stand in white stone in their real shapes, each named in a banner where the route passes nearest: Union Station, the Capitol, the Washington Monument, the Jefferson Memorial and the White House (seen across the Ellipse, too far to be named), plus the Tidal Basin and the Wharf, named only;
- East Potomac Golf Links, inside the Hains Point loop, is drawn as mown fairways and greens.

## Sources

| Part                                                                                            | Source                                                                                                                                                                                                                                                                       | Licence                                                            |
| ----------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| Route                                                                                           | The course author's own ride (a bike computer's recording), on roads and paths mapped in OpenStreetMap                                                                                                                                                                       | [ODbL 1.0](https://www.openstreetmap.org/copyright), for the roads |
| Ground and road heights (`terrain.bin`, `road.json`)                                            | U.S. Geological Survey [3D Elevation Program](https://www.usgs.gov/3d-elevation-program) 1 m DEM, tiles `USGS_one_meter_x32y431_MD_VA_Sandy_NCR_2014` and `USGS_one_meter_x32y432_MD_VA_Sandy_NCR_2014` (from [The National Map](https://apps.nationalmap.gov/downloader/))  | Public domain (U.S. Government work)                               |
| Buildings, landmarks, woods, trees, water, golf courses, street names (`scenery.json`); bridges | OpenStreetMap, through the Overpass API (bridges shape the road's heights)                                                                                                                                                                                                   | [ODbL 1.0](https://www.openstreetmap.org/copyright)                |
| Ground from above (`ground.jpg`)                                                                | USDA [National Agriculture Imagery Program](https://naip-usdaonline.hub.arcgis.com/) (NAIP), 30 cm, read from [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/naip): Virginia 2025, Maryland 2023, and Virginia 2021 in one patch (see Notes) | Public domain (U.S. Government work)                               |

**The route isn't in the repository.** It's a recording of the author's ride, with times, power and the start of the ride at home. Only the road line is published, and it starts and ends at a public junction:

- it begins after the first 0.43 km of the recording, the way to the junction and a short spur west along Franklin Street;
- it ends before the last 0.41 km, which goes back the same way, by the same spur.

`build.json` records the trimmed route's checksum, the DEM tiles, how current the OpenStreetMap data was, and the build command.

## Building it again

Only with the original recording, which isn't published:

1. Trim the recording to records 94–5118 (from the second pass through the junction, turning south onto 8th Street, to the first arrival back there, northbound). Save the positions as a GPX track, `tools/.cache/ride-junction-to-junction.gpx`; `build.json`'s checksum says whether it's the same.
2. Download the heights (887 MB, two 10 km tiles; no sign-in):

   ```bash
   mkdir -p tools/.cache/3dep-hains-point
   for t in x32y431 x32y432; do
     curl -L -o tools/.cache/3dep-hains-point/USGS_one_meter_${t}_MD_VA_Sandy_NCR_2014.tif \
       https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/MD_VA_Sandy_NCR_2014/TIFF/USGS_one_meter_${t}_MD_VA_Sandy_NCR_2014.tif
   done
   ```

3. Make the photo from above, `tools/.cache/naip-afternoon-ride/naip-soft.tif`. The square is `origin` ± `terrain.size / 2` in `course.json` (EPSG:26918), plus 50 m.
   1. Merge these NAIP quarter quads over the square at 2 m, the 2025 ones on top: `va_m_3807708_sw/se_18_030_20250826`, `va_m_3807716_nw/ne_18_030_20250809`, and `md_m_3807716_ne`, `md_m_3807708_sw/se`, `md_m_3807609_nw`, `md_m_3807601_sw` (`_18_030_20230901_20231018`).
   2. Over the cloud shadow (EPSG:26918 323893–325161 E, 4306593–4307819 N), blend in the 2021 Virginia quads (`_18_060_20210910`). Match their tones to the 2025 photo on the box's edge first, and feather the blend over 160 m.
   3. Average the result to 4 m and resample it back to 2 m (bilinear), so the photo fits the builder's 2.5 MB.
4. Run the `command` in `build.json` (with `.venv/bin/python` for `python`).

## Notes

- **Heights.** These come from the 2014 post-Sandy survey of the National Capital Region, two tiles without gaps.
- **The bridge at Rhode Island Avenue.** The trail crosses a footbridge over the railway cutting near Rhode Island Avenue. OpenStreetMap has the bridge, but about 18 m from where GPS put the ride, so the builder missed it, and the bare-ground DTM put a 5 m dip with 18 % ramps there. The bike computer's barometric altitude shows a steady 1.5 %. `--bridge 38.92166,-76.99624,38.92067,-76.99679` draws the road straight across, both ways.
- **Short detours.** Three are left out: two of about 70 m in and out of a dead end, one on each pass, and a 45 m jog.
- **Landmarks.** Each is the OpenStreetMap building at its point, with a shape of its own: Union Station `arches`, the Capitol `capitol`, the Monument `obelisk`, the Jefferson Memorial `dome`, the White House `box`. Union Station's height (29 m), the Jefferson Memorial's (39 m) and the White House's (21 m) are given, as OpenStreetMap's are missing or wrong. The shapes are simple; the sizes, places and directions are real.
- **Street signs.** At main streets only (OpenStreetMap trunk, primary, secondary and tertiary roads), 35 in all. None where the Metropolitan Branch Trail crosses Florida Avenue and M Street NE on its bridges.
- **Water.** The Potomac, the Anacostia, the Washington Channel and the Tidal Basin, from OpenStreetMap.
- **Buildings.** On (`--buildings`): about 8,700, kept back from the road as on every course. So in the city the road runs through open ground, with the blocks beyond.
- **Photo from above.** The 2025 Virginia photo has a cloud shadow over downtown, about 1 km west of the route. It is patched from 2021, a little lighter than the rest. The Maryland half, east of about North Capitol Street, is from 2023 and slightly greyer. The photo was softened to 4 m to fit the size limit. It is only seen in the distance, where that doesn't show.
- **Known flaws.** The joins between laps, and where the lanes split from or join a single road, can show a faint extra line on the road for 15–30 m.
