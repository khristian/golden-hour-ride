# Hains Point Loop

A 5.2 km loop of Ohio Drive round East Potomac Park, Washington, DC: south beside the Washington Channel to Hains Point, where it meets the Potomac, and back north along the river towards the Jefferson Memorial. Flat, on ground 1–3 m above the water: about 7 m of climbing in all. Riders start 2.3 km in, just before the point.

## Sources

| Part                                                 | Source                                                                                                                                                                                                                   | Licence                                                                                                                                   |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------- |
| Route                                                | ["Great Rides Washington D.C - Haines Point Loop"](https://ridewithgps.com/routes/31735549) on Ride with GPS (route 31735549), along roads mapped in OpenStreetMap                                                       | [ODbL 1.0](https://www.openstreetmap.org/copyright), for the roads                                                                        |
| Ground and road heights (`terrain.bin`, `road.json`) | U.S. Geological Survey [3D Elevation Program](https://www.usgs.gov/3d-elevation-program) 1 m DEM, tile `USGS_one_meter_x32y431_MD_VA_Sandy_NCR_2014` (from [The National Map](https://apps.nationalmap.gov/downloader/)) | Public domain (U.S. Government work)                                                                                                      |
| Buildings, woods, trees (`scenery.json`); bridges    | OpenStreetMap, through the Overpass API (bridges shape the road's heights)                                                                                                                                               | [ODbL 1.0](https://www.openstreetmap.org/copyright)                                                                                       |
| Ground from above (`ground.jpg`)                     | Copernicus Sentinel-2 level 2A, scene `S2C_18SUJ_20250603_0_L2A` (3 June 2025, 10 m), from the [Earth Search](https://earth-search.aws.element84.com/v1) catalogue with `fetch-sentinel2`                                | [Copernicus Sentinel data licence](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice): free, with credit |

The route's GPX isn't in the repository: it is the route author's, to publish or not. `build.json` records its checksum, the DEM tile used, the Sentinel-2 scene, how current the OpenStreetMap data was, and the build command.

## Building it again

1. Get the route as a GPX **track** from its Ride with GPS page and save it as `tools/.cache/hains-point-loop.gpx`; `build.json`'s checksum says whether it is the same file.
2. Download the heights (484 MB, one 10 km tile; no sign-in):

   ```bash
   mkdir -p tools/.cache/3dep-hains-point
   curl -L -o tools/.cache/3dep-hains-point/USGS_one_meter_x32y431_MD_VA_Sandy_NCR_2014.tif \
     https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/MD_VA_Sandy_NCR_2014/TIFF/USGS_one_meter_x32y431_MD_VA_Sandy_NCR_2014.tif
   ```

3. Read the photo from above (in seconds). It takes the clearest summer scene of the years given; 2025–2026 gives the one used here:

   ```bash
   .venv/bin/python -m tools.coursebuilder fetch-sentinel2 --route tools/.cache/hains-point-loop.gpx --out tools/.cache/s2-hains-point --margin 1300 --years 2025-2026
   ```

4. Run the `command` in `build.json` (with `.venv/bin/python` for `python`).

## Notes

- **Heights.** The tile comes from the 2014 post-Sandy survey of the National Capital Region, which covers the whole terrain square (DC and the Virginia shore) with no gaps. The newer Maryland and Northern Virginia surveys of the same tile don't cover the District.
- **Water.** The ride doesn't draw water, so the Washington Channel and the Potomac, flattened to their surface in the DTM, look like low flat ground near the road. Beyond 60–80 m the photo from above colours them as water.
- **Bridges.** The road passes under the 14th Street and railway bridges at the north end; the terrain model is bare ground, so the road stays on the ground beneath them.
