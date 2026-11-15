# Data license notice

The files in `data/` contain information from OpenStreetMap, which is made available under the
Open Database License (ODbL) 1.0.

(c) OpenStreetMap contributors. https://www.openstreetmap.org/copyright

Full license text: https://opendatacommons.org/licenses/odbl/1-0/

You are free to copy, distribute, transmit and adapt this data, as long as you credit OpenStreetMap and its
contributors. If you alter or build upon the data, you may distribute the result only under the same license.
Individual contents of the database are licensed under the Database Contents License:
https://opendatacommons.org/licenses/dbcl/1-0/

Extracts are derived from files published by Geofabrik GmbH (https://download.geofabrik.de/).

## Overture Maps Places (`data/*-overture-*.json`)

Files named `<city>-overture-<industry>.json` contain places from the Overture Maps Foundation Places theme
(https://overturemaps.org), not OpenStreetMap place data. Overture Places is released under the
Community Data License Agreement - Permissive, Version 2.0 (CDLA-Permissive-2.0,
https://cdla.dev/permissive-2-0/). Individual records can carry additional upstream licenses (Apache-2.0, or CC0 for
AllThePlaces records); each record lists its upstream datasets in `source_datasets`, and the Overture release
documentation is the authority: https://docs.overturemaps.org/attribution/

Required credit: "Overture Maps Foundation" (and the release in the file's `release` field).

OpenStreetMap is used in these files only to select the city: the OSM boundary relation polygon (ODbL, (c) OpenStreetMap
contributors) decides which Overture places fall inside the city. The files contain no OSM tags or OSM place records.
Because the boundary is OSM-derived, the attribution "(c) OpenStreetMap contributors" is kept in each file; if you
need a strict legal reading of whether the clipped selection is a derived database, take your own advice.

OSM extracts (`<city>-<industry>.json`) and Overture extracts are stored in separate files and are never merged here.
The n8n lead finder merges them at run time and records the provenance of every lead (`data_sources`).
