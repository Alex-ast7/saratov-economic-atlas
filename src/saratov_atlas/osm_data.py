"""Regional OSM collection and normalization, with PBF support."""
import argparse
import json
import shutil
from collections import Counter
from pathlib import Path
import requests
from .common import ROOT, read_json, region_config, run_id, sha256, utcnow, write_json
from .normalize import classify_osm, coordinate_status, number, text, valid_inn

QUERY = '''[out:json][timeout:120];
area["ISO3166-2"="RU-SAR"]->.region;
(
 nwr["man_made"="works"](area.region);
 nwr["industrial"](area.region);
 nwr["shop"](area.region);
 nwr["craft"](area.region);
 nwr["amenity"~"^(bank|atm|restaurant|cafe|fast_food|bar|pub|food_court)$"](area.region);
);
out meta center;'''


def normalize_elements(elements, config, snapshot_id):
    facilities = {}
    excluded = Counter()
    for element in elements:
        tags = element.get("tags") or {}
        category = classify_osm(tags)
        if not category:
            excluded["outside_selected_categories_or_inactive"] += 1
            continue
        point = element.get("center") or element
        lat, lon = number(point.get("lat")), number(point.get("lon"))
        inn = next((str(tags[key]) for key in ("ref:INN", "ref:inn", "operator:inn", "inn", "contact:inn") if valid_inn(tags.get(key))), None)
        source_type, source_id = element["type"], element["id"]
        identifier = f"osm:{source_type}:{source_id}"
        parts = [tags.get("addr:city"), tags.get("addr:street"), tags.get("addr:housenumber")]
        address = tags.get("addr:full") or ", ".join(str(x) for x in parts if x) or None
        facilities[identifier] = {
            "id": identifier, "organization_id": None,
            "name": text(tags.get("name") or tags.get("brand") or tags.get("operator")),
            "object_type": category, "classification_method": "osm_tags_not_official_okved",
            "osm_type": source_type, "osm_id": source_id,
            "osm_version": element.get("version"), "osm_modified_at": element.get("timestamp"),
            "lat": lat, "lon": lon,
            "coordinate_status": coordinate_status(lat, lon, config),
            "coordinate_method": element.get("coordinate_method") or ("osm_node" if source_type == "node" else "osm_bounds_center"),
            "city": text(tags.get("addr:city")), "city_method": "osm_address_tag",
            "address": address, "operator": text(tags.get("operator")),
            "brand": text(tags.get("brand")), "inn": inn,
            "tags": tags, "source_id": "openstreetmap", "snapshot_id": snapshot_id,
            "source_url": f"https://www.openstreetmap.org/{source_type}/{source_id}",
            "region_id": config["id"], "operating_status": "not_independently_verified",
        }
    return list(facilities.values()), dict(excluded)


def extract_pbf(path, config):
    import osmium
    from shapely.geometry import shape
    elements, errors = [], Counter()
    factory = osmium.geom.GeoJSONFactory()

    class Handler(osmium.SimpleHandler):
        def node(self, node):
            tags = dict(node.tags)
            if classify_osm(tags) and node.location.valid():
                elements.append({"type": "node", "id": node.id, "tags": tags,
                                 "version": node.version, "timestamp": node.timestamp.isoformat(),
                                 "lat": node.location.lat, "lon": node.location.lon,
                                 "coordinate_method": "osm_node"})

        def area(self, area):
            tags = dict(area.tags)
            if not classify_osm(tags):
                return
            try:
                geometry = shape(json.loads(factory.create_multipolygon(area)))
                point = geometry.representative_point()
                elements.append({"type": "way" if area.from_way() else "relation",
                                 "id": area.orig_id(), "tags": tags, "version": area.version,
                                 "timestamp": area.timestamp.isoformat(),
                                 "lat": point.y, "lon": point.x,
                                 "coordinate_method": "point_on_osm_polygon"})
            except (RuntimeError, ValueError) as error:
                errors[type(error).__name__] += 1

        def way(self, way):
            tags = dict(way.tags)
            if not classify_osm(tags) or way.is_closed():
                return
            try:
                geometry = shape(json.loads(factory.create_linestring(way)))
                point = geometry.interpolate(0.5, normalized=True)
                elements.append({"type": "way", "id": way.id, "tags": tags,
                                 "version": way.version, "timestamp": way.timestamp.isoformat(),
                                 "lat": point.y, "lon": point.x,
                                 "coordinate_method": "midpoint_on_osm_way"})
            except (RuntimeError, ValueError) as error:
                errors[type(error).__name__] += 1

    with osmium.io.Reader(str(path)) as reader:
        header = reader.header()
        source_timestamp = header.get("osmosis_replication_timestamp") or header.get("timestamp")
    handler = Handler()
    handler.apply_file(str(path), locations=True)
    return elements, {"source_timestamp": source_timestamp or None, "geometry_errors": dict(errors)}


def prepare_osm(root=ROOT, pbf=None, endpoint="https://overpass-api.de/api/interpreter"):
    root = Path(root)
    config = region_config(root)
    snapshot_id = run_id("osm")
    folder = root / "data/raw/osm" / snapshot_id
    folder.mkdir(parents=True, exist_ok=False)
    manifest = {"id": snapshot_id, "source_id": "openstreetmap", "started_at": utcnow(),
                "region_id": config["id"], "status": "collecting", "errors": [],
                "attribution": "© OpenStreetMap contributors", "license": "ODbL-1.0",
                "license_url": "https://www.openstreetmap.org/copyright",
                "scope": "selected_categories_not_all_enterprises"}
    write_json(folder / "manifest.json", manifest)
    try:
        if pbf:
            snapshot_pbf = folder / "source.osm.pbf"
            shutil.copyfile(pbf, snapshot_pbf)
            manifest.update({"method": "regional_pbf", "source_url": config["osm_url"],
                             "raw_file": str(snapshot_pbf.relative_to(root)), "raw_sha256": sha256(snapshot_pbf)})
            elements, extra = extract_pbf(snapshot_pbf, config)
            manifest.update(extra)
            write_json(folder / "selected_elements.json", {"elements": elements})
        else:
            manifest.update({"method": "overpass_selected_categories", "source_url": endpoint, "query": QUERY})
            response = requests.get(endpoint, params={"data": QUERY}, timeout=(15, 180),
                                    headers={"User-Agent": "SaratovEconomicAtlas/0.1 academic data collection"})
            response.raise_for_status()
            payload = response.json()
            write_json(folder / "response.json", payload)
            if payload.get("remark") or not isinstance(payload.get("elements"), list):
                raise ValueError(f"Incomplete Overpass response: {payload.get('remark')}")
            elements = payload["elements"]
            if not elements:
                raise ValueError("Empty regional OSM response; collection is not accepted as complete")
            manifest["source_timestamp"] = payload.get("osm3s", {}).get("timestamp_osm_base")
            manifest["raw_file"] = str((folder / "response.json").relative_to(root))
            manifest["raw_sha256"] = sha256(folder / "response.json")
        facilities, excluded = normalize_elements(elements, config, snapshot_id)
        write_json(folder / "facilities.json", facilities)
        manifest.update({"status": "complete_selected_categories", "records": len(facilities),
                         "excluded": excluded, "facilities_file": str((folder / "facilities.json").relative_to(root)),
                         "category_counts": dict(Counter(f["object_type"] for f in facilities))})
    except Exception as error:
        manifest["status"] = "failed"
        manifest["errors"].append({"at": utcnow(), "message": str(error)})
    manifest["finished_at"] = utcnow()
    write_json(folder / "manifest.json", manifest)
    return folder / "manifest.json", manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--pbf", type=Path)
    parser.add_argument("--endpoint", default="https://overpass-api.de/api/interpreter")
    args = parser.parse_args()
    path, manifest = prepare_osm(args.root, args.pbf, args.endpoint)
    print(json.dumps({"manifest": str(path), "status": manifest["status"], "records": manifest.get("records"), "errors": manifest["errors"]}, ensure_ascii=False), flush=True)
    return 0 if manifest["status"] == "complete_selected_categories" else 2
