#!/usr/bin/env python3
"""City-key helpers shared with the n8n "Select Dataset" node.

keySlug / regionToken / cityKey are a line-for-line port of the functions in the n8n workflow
("Select Dataset" Code node) and MUST stay identical to them.

city_key = <country>-<region>-<city>, e.g. us-tx-houston, pk-pb-lahore.
Registry key (cities.json) = dataset file prefix: data/<key>-<industry>.json and
data/<key>-overture-<industry>.json. Legacy keys (austin-tx, houston-tx) stay valid.

CLI (stdlib only, Python 3.12):
  resolve_city.py key --country US --region Texas --city Austin       -> us-tx-austin
  resolve_city.py select [--cities "austin-tx,houston-tx" | all]      -> one validated registry key per line
  resolve_city.py show <registry-key>                                 -> registry entry as JSON
"""
import argparse
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY = os.path.join(os.path.dirname(HERE), "cities.json")

US_REGIONS = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar", "california": "ca", "colorado": "co",
    "connecticut": "ct", "delaware": "de", "florida": "fl", "georgia": "ga", "hawaii": "hi", "idaho": "id",
    "illinois": "il", "indiana": "in", "iowa": "ia", "kansas": "ks", "kentucky": "ky", "louisiana": "la",
    "maine": "me", "maryland": "md", "massachusetts": "ma", "michigan": "mi", "minnesota": "mn",
    "mississippi": "ms", "missouri": "mo", "montana": "mt", "nebraska": "ne", "nevada": "nv",
    "new-hampshire": "nh", "new-jersey": "nj", "new-mexico": "nm", "new-york": "ny", "north-carolina": "nc",
    "north-dakota": "nd", "ohio": "oh", "oklahoma": "ok", "oregon": "or", "pennsylvania": "pa",
    "rhode-island": "ri", "south-carolina": "sc", "south-dakota": "sd", "tennessee": "tn", "texas": "tx",
    "utah": "ut", "vermont": "vt", "virginia": "va", "washington": "wa", "west-virginia": "wv",
    "wisconsin": "wi", "wyoming": "wy", "district-of-columbia": "dc", "puerto-rico": "pr",
}
CA_REGIONS = {
    "alberta": "ab", "british-columbia": "bc", "manitoba": "mb", "new-brunswick": "nb",
    "newfoundland-and-labrador": "nl", "nova-scotia": "ns", "ontario": "on", "prince-edward-island": "pe",
    "quebec": "qc", "saskatchewan": "sk", "northwest-territories": "nt", "nunavut": "nu", "yukon": "yt",
}
INDUSTRIES = ("restaurant", "real_estate")


def key_slug(v):
    s = "" if v is None else str(v)
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not (0x300 <= ord(ch) <= 0x36F))
    return re.sub(r"^-+|-+$", "", re.sub(r"[^a-z0-9]+", "-", s.lower()))


def region_token(cc, region):
    c = str(cc or "").strip().lower()
    raw = "" if region is None else str(region).strip()
    if not raw:
        return ""
    m = re.match(r"^([a-z]{2})-([a-z0-9]{1,3})$", raw, re.I)
    if m and m.group(1).lower() == c:
        return m.group(2).lower()
    n = key_slug(raw)
    if c == "us" and n in US_REGIONS:
        return US_REGIONS[n]
    if c == "ca" and n in CA_REGIONS:
        return CA_REGIONS[n]
    return n


def city_key(cc, region, city):
    c = str(cc or "").strip().lower()
    name = key_slug(city)
    if not re.match(r"^[a-z]{2}$", c) or not name:
        return ""
    return "-".join(p for p in (c, region_token(c, region), name) if p)


def load_registry(path=REGISTRY):
    with open(path, encoding="utf-8") as f:
        reg = json.load(f)
    if not isinstance(reg, dict):
        raise SystemExit("cities.json must be an object keyed by registry key")
    return reg


def entry_country(key, entry):
    """Country code of a registry entry: explicit field, else the city_key prefix, else US (legacy keys)."""
    cc = str(entry.get("country_code") or "").strip().lower()
    if cc:
        return cc
    ck = str(entry.get("city_key") or "")
    if re.match(r"^[a-z]{2}-", ck):
        return ck[:2]
    return "us"


def select(spec, reg):
    """Validate a selected-city list. 'all' / empty = every registry key. Unknown keys fail loudly."""
    spec = (spec or "").strip()
    if spec.lower() in ("", "all", "*"):
        return list(reg)
    wanted, seen = [], set()
    for part in re.split(r"[,\s]+", spec):
        if part and part not in seen:
            seen.add(part)
            wanted.append(part)
    missing = [w for w in wanted if w not in reg]
    if missing:
        raise SystemExit("Not in cities.json: %s (known: %s)" % (", ".join(missing), ", ".join(reg)))
    return wanted


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("key")
    k.add_argument("--country", required=True)
    k.add_argument("--region", default="")
    k.add_argument("--city", required=True)
    s = sub.add_parser("select")
    s.add_argument("--cities", default="all")
    s.add_argument("--registry", default=REGISTRY)
    sh = sub.add_parser("show")
    sh.add_argument("slug")
    sh.add_argument("--registry", default=REGISTRY)
    a = ap.parse_args(argv)
    if a.cmd == "key":
        out = city_key(a.country, a.region, a.city)
        if not out:
            raise SystemExit("cannot build a city_key from the given country/city")
        print(out)
    elif a.cmd == "select":
        for slug in select(a.cities, load_registry(a.registry)):
            print(slug)
    else:
        reg = load_registry(a.registry)
        if a.slug not in reg:
            raise SystemExit("Not in cities.json: " + a.slug)
        print(json.dumps(reg[a.slug], indent=2))


if __name__ == "__main__":
    main()
