#!/usr/bin/env python3
"""Build per-city Overture Maps Places extracts for the n8n lead finder.

Usage: build_overture.py [--cities "austin-tx,houston-tx" | all] [--industries restaurant,real_estate] [--release R]

For every selected registry city (cities.json) and industry this writes
  data/<registry-key>-overture-<industry>.json   {source, release, attribution, extract{...}, records[...]}
  data/<registry-key>-overture-stats.json
which is exactly what the n8n nodes "Fetch Overture Extract" / "Check Overture Extract" / "Normalize and
Deduplicate" read. The extract is a RAW, category-prefiltered superset: n8n still applies every quality gate
(confidence >= 0.6, strict category, open/unknown status, chain/brand, locality, placeholder names,
duplicates). Nothing here weakens or replaces those gates.

Pipeline: STAC catalog -> latest release (or --release / OVERTURE_RELEASE) -> DuckDB reads the public
release parquet on S3 (anonymous, bbox pre-filter) -> clip to the city's OSM boundary relation polygon
(same relation as the OSM extract; polygon via Nominatim lookup) -> JSON.

operating_status: 'open' is kept as 'open'; a missing status is UNKNOWN and is written as "" (n8n keeps
unknown, rejects any other value); permanently/temporarily closed places are dropped here and counted.

Python 3.12 compatible. Requires: duckdb (requirements.txt).
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import resolve_city  # noqa: E402

UA = "osm-lead-extracts/1.0 (https://github.com/{repo})".format(
    repo=os.environ.get("GITHUB_REPOSITORY", "osm-lead-extracts"))
DATA = "data"
DIAG = "diagnostics/last-overture-failure.txt"
STAC = "https://stac.overturemaps.org/catalog.json"
S3 = "s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*"
MAX_RECORDS = 25000  # n8n Cloud safety cap enforced by "Check Overture Extract"

ATTRIBUTION = ("Overture Maps Foundation, Places theme (https://overturemaps.org). Licensed CDLA-Permissive-2.0; "
               "individual records may carry Apache-2.0 or CC0 upstream licences (source_datasets). "
               "Clipped to a city boundary derived from OpenStreetMap (c) OpenStreetMap contributors, ODbL 1.0.")

# Raw category prefilter (taxonomy.primary / hierarchy, or legacy categories.primary). n8n applies the strict rules.
# (regex, also_check_hierarchy). real_estate mirrors the n8n gate (primary category only): real_estate,
# real_estate_(agent|agents|agency|broker|brokerage|service|services|office), estate_agent, property_manag*.
CATEGORY_REGEX = {
    "restaurant": ("restaurant", True),
    "real_estate": ("^real_estate$|(^|_)(real_estate_(agent|agents|agency|broker|brokerage|service|services|office)|estate_agent|property_manag)", False),
}


def write_failure(text):
    os.makedirs("diagnostics", exist_ok=True)
    with open(DIAG, "w") as f:
        f.write(text)


def http_json(url, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(5 * (i + 1))
    raise SystemExit("request failed: %s (%s)" % (url, last))


def latest_release(override=None):
    rel = override or os.environ.get("OVERTURE_RELEASE")
    if rel:
        return rel
    rel = http_json(STAC).get("latest")
    if not rel:
        raise SystemExit("STAC catalog has no 'latest' release")
    return rel


def boundary_polygon(relation_id):
    """OSM relation polygon (GeoJSON geometry) via Nominatim lookup. Same relation as the OSM build."""
    url = "https://nominatim.openstreetmap.org/lookup?" + urllib.parse.urlencode(
        {"osm_ids": "R%d" % relation_id, "format": "jsonv2", "polygon_geojson": 1, "polygon_threshold": 0})
    res = http_json(url)
    time.sleep(1.1)  # Nominatim usage policy: max 1 request/second
    geom = res[0].get("geojson") if res else None
    if not geom or geom.get("type") not in ("Polygon", "MultiPolygon"):
        raise SystemExit("No polygon geometry for OSM relation %s" % relation_id)
    return geom


def bbox_of(geom):
    xs, ys = [], []

    def walk(c):
        if c and isinstance(c[0], (int, float)):
            xs.append(c[0]); ys.append(c[1])
        else:
            for x in c:
                walk(x)
    walk(geom["coordinates"])
    return min(xs), min(ys), max(xs), max(ys)


def connect():
    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial;")
    con.execute("SET s3_region='us-west-2'")
    return con


def clean(v):
    return "" if v is None else str(v).strip()


def query_places(con, release, geom, industry):
    src = S3.format(release=release)
    cols = {r[0] for r in con.execute("DESCRIBE SELECT * FROM read_parquet('%s')" % src).fetchall()}
    if "taxonomy" in cols:
        prim = "taxonomy.primary"
        hier = "taxonomy.hierarchy"
    elif "categories" in cols:  # releases before the taxonomy migration
        prim = "categories.primary"
        hier = "list_value(categories.primary)"
    else:
        raise SystemExit("places schema has neither taxonomy nor categories")
    status = "operating_status" if "operating_status" in cols else "NULL::VARCHAR"
    brand_w = "brand.wikidata" if "brand" in cols else "NULL::VARCHAR"
    brand_n = 'brand.names."primary"' if "brand" in cols else "NULL::VARCHAR"
    x0, y0, x1, y1 = bbox_of(geom)
    sql = """
      SELECT id,
             names."primary" AS name,
             ST_Y(geometry) AS lat, ST_X(geometry) AS lon,
             confidence,
             {prim} AS taxonomy_primary,
             {hier} AS taxonomy_hierarchy,
             {status} AS operating_status,
             {brand_w} AS brand_wikidata, {brand_n} AS brand_name,
             addresses[1].freeform AS address_freeform, addresses[1].locality AS address_locality,
             addresses[1].region AS address_region, addresses[1].postcode AS address_postcode,
             addresses[1].country AS address_country,
             phones, websites, emails,
             list_distinct(list_transform(COALESCE(sources, []), lambda s: s.dataset)) AS source_datasets
      FROM read_parquet('{src}')
      WHERE bbox.xmin >= ? AND bbox.xmax <= ? AND bbox.ymin >= ? AND bbox.ymax <= ?
        AND names."primary" IS NOT NULL
        AND (regexp_matches(lower(COALESCE({prim}, '')), ?)
             OR (? AND list_bool_or(list_transform(COALESCE({hier}, []), lambda h: regexp_matches(lower(h), ?)))))
        AND ST_Within(geometry, ST_GeomFromGeoJSON(?))
      ORDER BY id
    """.format(src=src, prim=prim, hier=hier, status=status, brand_w=brand_w, brand_n=brand_n)
    rx, use_hier = CATEGORY_REGEX[industry]
    cur = con.execute(sql, [x0, x1, y0, y1, rx, use_hier, rx, json.dumps(geom)])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def to_record(r):
    st = clean(r["operating_status"]).lower()
    conf = r["confidence"]
    return {
        "id": clean(r["id"]),
        "name": clean(r["name"]),
        "lat": round(float(r["lat"]), 7),
        "lon": round(float(r["lon"]), 7),
        "confidence": None if conf is None else round(float(conf), 4),
        "taxonomy_primary": clean(r["taxonomy_primary"]).lower(),
        "taxonomy_hierarchy": [clean(h).lower() for h in (r["taxonomy_hierarchy"] or []) if clean(h)],
        "operating_status": st,            # "open" or "" (unknown); closed places are filtered before this point
        "operating_status_known": bool(st),
        "brand_wikidata": clean(r["brand_wikidata"]),
        "brand_name": clean(r["brand_name"]),
        "address_freeform": clean(r["address_freeform"]),
        "address_locality": clean(r["address_locality"]),
        "address_region": clean(r["address_region"]),
        "address_postcode": clean(r["address_postcode"]),
        "address_country": clean(r["address_country"]).upper(),
        "phones": [clean(p) for p in (r["phones"] or []) if clean(p)],
        "websites": [clean(w) for w in (r["websites"] or []) if clean(w)],
        "emails": [clean(e) for e in (r["emails"] or []) if clean(e)],
        "source_datasets": sorted({clean(s) for s in (r["source_datasets"] or []) if clean(s)}),
    }


def build_city(con, slug, entry, release, industries, stats_all):
    rel_id = int(entry["osm_relation_id"])
    geom = boundary_polygon(rel_id)
    stats = {"city": slug, "osm_relation_id": rel_id, "release": release, "boundary_geometry": geom["type"],
             "industries": {}}
    for ind in industries:
        rows = query_places(con, release, geom, ind)
        closed, recs = 0, []
        for r in rows:
            if clean(r["operating_status"]).lower() not in ("", "open"):
                closed += 1
                continue
            recs.append(to_record(r))
        if len(recs) > MAX_RECORDS:
            raise SystemExit("%s/%s: %d records exceed the n8n safety cap of %d" % (slug, ind, len(recs), MAX_RECORDS))
        unknown = sum(1 for x in recs if not x["operating_status_known"])
        doc = {
            "version": 1,
            "generator": "osm-lead-extracts build_overture.py (DuckDB + Overture Maps release parquet)",
            "source": "overture_maps_places",
            "release": release,
            "attribution": ATTRIBUTION,
            "extract": {"city": slug, "name": entry.get("name", slug), "industry": ind, "osm_relation_id": rel_id,
                        "boundary_source": "osm_relation_%d_polygon_via_nominatim" % rel_id,
                        "record_count": len(recs), "min_confidence_applied_here": None},
            "records": recs,
        }
        path = os.path.join(DATA, "%s-overture-%s.json" % (slug, ind))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
        stats["industries"][ind] = {"file": path, "records": len(recs), "operating_status_unknown": unknown,
                                    "dropped_closed": closed, "bytes": os.path.getsize(path)}
        print("%s %s: %d records (%d unknown status, %d closed dropped)" % (slug, ind, len(recs), unknown, closed), flush=True)
    with open(os.path.join(DATA, "%s-overture-stats.json" % slug), "w") as f:
        json.dump(stats, f, indent=2)
    stats_all.append(stats)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cities", default="all", help="comma-separated registry keys, or 'all'")
    ap.add_argument("--industries", default=",".join(resolve_city.INDUSTRIES))
    ap.add_argument("--release", default=None)
    ap.add_argument("--registry", default=resolve_city.REGISTRY)
    a = ap.parse_args()
    industries = [i for i in a.industries.split(",") if i]
    bad = [i for i in industries if i not in CATEGORY_REGEX]
    if bad:
        raise SystemExit("unsupported industries: " + ", ".join(bad))
    reg = resolve_city.load_registry(a.registry)
    slugs = resolve_city.select(a.cities, reg)
    if os.path.exists(DIAG):
        os.remove(DIAG)
    os.makedirs(DATA, exist_ok=True)
    release = latest_release(a.release)
    print("Overture release", release, "cities", slugs, flush=True)
    con = connect()
    failed, stats_all = [], []
    for slug in slugs:  # one failing city never blocks the others
        try:
            build_city(con, slug, reg[slug], release, industries, stats_all)
        except (SystemExit, Exception) as e:  # noqa: BLE001
            failed.append("%s: %s" % (slug, e))
            print("FAILED", slug, e, flush=True)
    if failed:
        write_failure("overture build failures (release %s):\n%s\n" % (release, "\n".join(failed)))
        raise SystemExit("Overture build failed for: " + "; ".join(failed))
    write_failure("none - last Overture build succeeded (release %s, run %s)\n" % (release, os.environ.get("GITHUB_RUN_ID")))


if __name__ == "__main__":
    main()
