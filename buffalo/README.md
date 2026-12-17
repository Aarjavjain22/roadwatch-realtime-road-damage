# Buffalo offline handoff

Open `RoadWatch_Buffalo_Demo.html` directly in a modern browser. All data, image thumbnails and rendering code are inline. The separate SQLite database is for analysis. No server, Docker, API key or model is needed.

Drag the map, zoom with the wheel or buttons, and select markers to inspect records. Filter by 311 status and scrub or play the 2024 timeline. Report status is the source snapshot, not reconstructed history. The gallery plays separately. The ten GoPro frames are from the start of Video 3 Morning, with no verified GPS join or damage inference. Review and download an editable text draft locally. The page never contacts 311.

## Rebuild from the repository root

Use Python 3.10+ with SQLite support. To reuse the handoff frames offline, point to the supplied database and choose a separate destination. This path requires only the Python standard library.

```sh
python3 -m buffalo.build out --frames-db /path/to/roadwatch_buffalo.db
```

Omit the option for a media-free build. A successful build replaces both named outputs in the destination. To resample from the [Drive folder](https://drive.google.com/drive/folders/12uOuqw3xqLn3BlrL0TlzJGFfIwdA6rwe), use a Python installation with compatible wheels for your Mac.

```sh
python3 -m pip install --only-binary=:all: --no-cache-dir Pillow av pytest
python3 -m buffalo.build out --zip 'https://drive.usercontent.google.com/download?id=1dxXLlNE3BEz7w_D1A9LXdsToi9_3cJQ-&export=download&confirm=t'
python3 -m pytest -q
```

A local ZIP path also works. The sampler uses ZIP64 metadata and validated HTTP byte ranges. It reads only the selected member plus bounded read-ahead. For a trailing MP4 index it streams through the compressed member (about 317 MB of traffic for the default clip), retaining a 64 MiB prefix and up to 8 MiB of tail in memory. It never writes a video or ZIP to disk. Other clips with larger indexes or frames outside the prefix may require different limits. A server ignoring range requests is rejected. The database stores only resized JPEGs with member names and timestamps. The two sampling tests require Pillow and the MP4 test also requires PyAV.

## Data and coverage

The checked-in compressed JSON contains public data only. The map covers the Census Buffalo city bounding box with margins, including parts of neighboring communities. Reports with unusable coordinates are excluded. The importer handles reversed latitude and longitude. Nearby same-kind reports on the same street are grouped within 30 m and seven days of the earliest report in a group. Each case remains in `reports` and links to `hazards`. A site is a candidate for review, not a confirmed defect.

For a data refresh, install pyshp and run `python3 -m buffalo.prepare INPUT_DIRECTORY` with these input names. This overwrites the snapshot. Check provider schemas and update snapshot dates in the viewer when refreshing.

| Input | Source |
| --- | --- |
| roads.zip, water, bound | US Census [Erie roads](https://www2.census.gov/geo/tiger/TIGER2024/ROADS/tl_2024_36029_roads.zip), [Erie water](https://www2.census.gov/geo/tiger/TIGER2024/AREAWATER/tl_2024_36029_areawater.zip), [NY places](https://www2.census.gov/geo/tiger/TIGER2024/PLACE/tl_2024_36_place.zip), all ZIP files |
| cases | [Buffalo 311](https://data.buffalony.gov/resource/3tj7-3tdz.json), SoQL filter `type='Pothole Issue' AND createddate >= '2024-01-01' AND createddate < '2025-01-01'`, limit 20000, select createddate, casenumber, street, status, longitude, latitude. Available geolocated records begin May 11. |
| wx | [NOAA GSOD Buffalo Niagara airport 2024](https://www.ncei.noaa.gov/data/global-summary-of-the-day/access/2024/72528014733.csv) |
| fars | [NHTSA FARS 2023 national CSV ZIP](https://static.nhtsa.gov/nhtsa/downloads/FARS/2023/National/FARS2023NationalCSV.zip), fatal crashes only |
| brid | [US DOT National Bridge Inventory](https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/NTAD_National_Bridge_Inventory/FeatureServer/0/query?geometry=-78.93,42.82,-78.79,42.97&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&outFields=*&f=geojson) |
| events.json, cameras.json | [511NY events](https://api-511x-nysdot.carsprogram.org/events/map-features) and [camera locations](https://api-511x-nysdot.carsprogram.org/cameras/map-features), December 2026 snapshot including inactive road conditions. No live imagery. |
