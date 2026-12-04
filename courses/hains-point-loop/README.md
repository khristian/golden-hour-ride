# Hains Point Loop

A 5.2 km loop of Ohio Drive round East Potomac Park, Washington, DC: south beside the Washington Channel to Hains Point, where it meets the Potomac, and back north along the river towards the Jefferson Memorial. Flat, on ground 1–3 m above the water: about 7 m of climbing in all. Riders start 2.3 km in, just before the point.

## Sources

| Part                                                   | Source                                                                                                                                                                                                                                                                                   | Licence                                                                                                                                   |
| ------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| Route                                                  | ["Great Rides Washington D.C - Haines Point Loop"](https://ridewithgps.com/routes/31735549) on Ride with GPS (route 31735549), along roads mapped in OpenStreetMap                                                                                                                       | [ODbL 1.0](https://www.openstreetmap.org/copyright), for the roads                                                                        |
| Ground and road heights (`terrain.bin`, `road.json`)   | U.S. Geological Survey [3D Elevation Program](https://www.usgs.gov/3d-elevation-program) 1 m DEM, tile `USGS_one_meter_x32y431_MD_VA_Sandy_NCR_2014` (from [The National Map](https://apps.nationalmap.gov/downloader/))                                                                 | Public domain (U.S. Government work)                                                                                                      |
| Buildings, woods, trees (`scenery.json`); bridges      | OpenStreetMap, through the Overpass API (bridges shape the road's heights)                                                                                                                                                                                                               | [ODbL 1.0](https://www.openstreetmap.org/copyright)                                                                                       |
| Ground from above (`ground.jpg`)                       | USDA [National Agriculture Imagery Program](https://naip-usdaonline.hub.arcgis.com/) (NAIP) 2025, 30 cm, quarter quads `m_3807708_se_18_030_20250826` and `m_3807716_ne_18_030_20250809`, read from [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/naip) | Public domain (U.S. Government work)                                                                                                      |
| The photo's south-east edge (a 45 m strip NAIP misses) | Copernicus Sentinel-2 level 2A, scene `S2C_18SUJ_20250603_0_L2A` (3 June 2025, 10 m), with `fetch-sentinel2`                                                                                                                                                                             | [Copernicus Sentinel data licence](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice): free, with credit |

The route's GPX isn't in the repository: it is the route author's, to publish or not. `build.json` records its checksum, the DEM tile used, the Sentinel-2 scene, how current the OpenStreetMap data was, and the build command.

## Building it again

1. Get the route as a GPX **track** from its Ride with GPS page and save it as `tools/.cache/hains-point-loop.gpx`; `build.json`'s checksum says whether it is the same file.
2. Download the heights (484 MB, one 10 km tile; no sign-in):

   ```bash
   mkdir -p tools/.cache/3dep-hains-point
   curl -L -o tools/.cache/3dep-hains-point/USGS_one_meter_x32y431_MD_VA_Sandy_NCR_2014.tif \
     https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/MD_VA_Sandy_NCR_2014/TIFF/USGS_one_meter_x32y431_MD_VA_Sandy_NCR_2014.tif
   ```

3. Read the photo from above. NAIP: the two quarter quads above, over the terrain square, at 1 m, merged into one GeoTIFF (the square is `origin` ± `terrain.size / 2` in `course.json`, in EPSG:26918, the photos' own system):

   ```python
   import json, urllib.request, rasterio
   from rasterio.merge import merge
   c = json.load(open("courses/hains-point-loop/course.json"))
   x, y, h = c["origin"]["x"], c["origin"]["y"], c["terrain"]["size"] / 2 + 50
   token = json.load(urllib.request.urlopen("https://planetarycomputer.microsoft.com/api/sas/v1/token/naip"))["token"]
   base = "https://naipeuwest.blob.core.windows.net/naip/v002/va/2025/va_030cm_2025/38077/"
   files = ["m_3807708_se_18_030_20250826.tif", "m_3807716_ne_18_030_20250809.tif"]
   srcs = [rasterio.open(f"/vsicurl/{base}{f}?{token}") for f in files]
   data, transform = merge(srcs, bounds=(x - h, y - h, x + h, y + h), res=1.0, indexes=[1, 2, 3], nodata=0)
   profile = dict(driver="GTiff", width=data.shape[2], height=data.shape[1], count=3, dtype="uint8",
                  crs=srcs[0].crs, transform=transform, nodata=0, compress="deflate")
   with rasterio.open("tools/.cache/naip-hains-point/naip-2025.tif", "w", **profile) as out:
       out.write(data)
   ```

   And Sentinel-2, for the strip NAIP misses (in seconds; 2025–2026 gives the scene used here):

   ```bash
   .venv/bin/python -m tools.coursebuilder fetch-sentinel2 --route tools/.cache/hains-point-loop.gpx --out tools/.cache/s2-hains-point --margin 1300 --years 2025-2026
   ```

4. Run the `command` in `build.json` (with `.venv/bin/python` for `python`). It needs a builder with water and `--buildings` (the `feature/water` and `feature/buildings` changes).

## Notes

- **Heights.** The tile comes from the 2014 post-Sandy survey of the National Capital Region, which covers the whole terrain square (DC and the Virginia shore) with no gaps. The newer Maryland and Northern Virginia surveys of the same tile don't cover the District.
- **Water.** The Washington Channel, the Potomac, the Tidal Basin and the Anacostia come from OpenStreetMap (`water` in `scenery.json`, 7.5 km² of the square). The DTM is flattened to their surface, and the ride draws them as still water mirroring the sky.
- **Buildings.** On (`--buildings`): Southwest DC and the Wharf across the channel, Crystal City across the river, and the taller landmarks further off (the Washington Monument, the Capitol), which the golden-hour haze mostly hides. 320 of the 560 have no height in OpenStreetMap and get the builder's default, 5.6 m, so some blocks are lower than they really are.
- **Photo from above.** NAIP's 30 cm photos are brought to 2.4 m per pixel (the builder's size for a 5 km square), four times finer than Sentinel-2's 10 m. The two quarter quads were flown 17 days apart, so the river's tone changes across them, far from the road.
- **Bridges.** The road passes under the 14th Street and railway bridges at the north end; the terrain model is bare ground, so the road stays on the ground beneath them.
