# osm-lead-extracts

Small, per-city JSON extracts of business data for lead discovery:

* **OpenStreetMap** extracts, built from the free [Geofabrik](https://download.geofabrik.de/) state extract with
  [osmium-tool](https://osmcode.org/osmium-tool/). The format is Overpass-compatible (`{ "elements": [ ... ] }`, as returned
  by `out tags center`).
* **Overture Maps Places** extracts, built from the latest [Overture Maps](https://overturemaps.org) release
  (`{ "source": "overture_maps_places", "records": [ ... ] }`).

## Data files (pilot: Austin and Houston, Texas)

| File | Contents |
|---|---|
| `data/<city>-restaurant.json` | OSM: named `amenity=restaurant` / `amenity=fast_food` inside the city boundary |
| `data/<city>-real_estate.json` | OSM: named `office=estate_agent`, `shop=estate_agent`, `office=property_management`, `office=real_estate`, `office=real_estate_agent` |
| `data/<city>-stats.json` | OSM: element counts, byte sizes, stage timings, source timestamp of the latest build |
| `data/<city>-overture-restaurant.json` | Overture: restaurant-family places inside the city boundary |
| `data/<city>-overture-real_estate.json` | Overture: estate agents, real-estate services and property managers inside the city boundary |
| `data/<city>-overture-stats.json` | Overture: release, record counts, unknown/closed status counts |

`<city>` is the registry key in `cities.json` (for example `austin-tx`, `houston-tx`).

OSM elements keep their `type` (`node`, `way`, `relation`), `id`, all `tags`, and `lat`/`lon` (nodes) or `center` (ways and
relations, centre of the bounding box like Overpass). The OSM URL is `https://www.openstreetmap.org/<type>/<id>`.

Overture records keep: `id`, `name`, `lat`, `lon`, `confidence`, `taxonomy_primary`, `taxonomy_hierarchy`,
`operating_status`, `brand_wikidata`, `brand_name`, `address_*`, `phones`, `websites`, `emails`, `source_datasets`.

## Attribution and license

The OSM data files contain data (c) [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, made available
under the [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
If you use or redistribute them, credit "(c) OpenStreetMap contributors" and keep the data under ODbL
(share-alike applies to derived databases). The Overture files contain places from the Overture Maps Foundation under
CDLA-Permissive-2.0 (some records Apache-2.0 / CC0 upstream); credit "Overture Maps Foundation". The Overture files use an
OSM boundary polygon only to select the city. See `DATA-LICENSE.md`. The build scripts are MIT licensed (`LICENSE`).
The underlying OSM extract is produced by Geofabrik GmbH from OpenStreetMap data.

## How it works

`scripts/build_extract.py` (OSM) downloads the state PBF (MD5-verified), builds the city polygon from the OSM boundary
relation, clips with `osmium extract`, filters tags with `osmium tags-filter`, exports with `osmium export`, and writes
Overpass-style JSON. The `Build OSM extracts` workflow is manual (`workflow_dispatch`) and commits only when the output
changed. Optional input `cities` (e.g. `austin-tx`) builds only the selected cities; the default builds every city in
`cities.json`.

`scripts/build_overture.py` (Overture, Python 3.12, `pip install -r requirements.txt`) reads the public Overture Places
parquet on S3 with DuckDB, clips it to the same OSM relation polygon as the OSM extract, and writes the files above.
The `Build Overture Places extracts` workflow is manual and takes `cities` (registry keys or `all`) and an optional
`release` (default: latest in the Overture STAC catalog). Locally:

```
pip install -r requirements.txt
python scripts/build_overture.py --cities austin-tx --industries restaurant
```

`scripts/resolve_city.py` holds the `city_key` helpers (`us-tx-austin`, `pk-pb-lahore`) that must stay identical to the
n8n `Select Dataset` node, plus validation of the selected-city list.

### Quality rules stay in n8n

The Overture extract is a raw, category-prefiltered superset. The n8n lead finder still applies every gate: confidence >= 0.6,
strict category (sit-down restaurant, estate agent / property manager), `operating_status` open or unknown (explicitly closed
places are dropped; a missing status is written as `""` = unknown), chain/brand exclusion, city/country match, placeholder
names, duplicate and cross-source (OSM) merging. Overture emails are never used for outreach.

Adding a city: add an entry (with `osm_relation_id`) to `cities.json`, then run both workflows with that key.

Limitations: OSM data is up to about a day old and Overture up to about a release (monthly) old; listings are only as complete
as the sources; a name is required. Scheduled workflows in public repositories are disabled by GitHub after 60 days without
repository activity.
