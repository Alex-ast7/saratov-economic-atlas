"""Build versioned website-ready datasets from immutable source snapshots."""
import argparse
import math
from collections import Counter, defaultdict
from pathlib import Path
import shutil
from .common import ROOT, page_vacancies, read_json, region_config, run_id, sha256, utcnow, write_json
from .normalize import normalize_jobs, normalized_name


def distance_m(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    value = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371008.8 * 2 * math.asin(min(1, math.sqrt(value)))


def names_agree(organization, facility):
    company_names = [normalized_name(x) for x in organization["aliases"]]
    facility_names = [normalized_name(facility.get(key)) for key in ("name", "brand", "operator")]
    for left in company_names:
        for right in facility_names:
            if len(left) >= 5 and len(right) >= 5 and left == right:
                return "exact_normalized_name"
            if min(len(left), len(right)) >= 8 and (left in right or right in left):
                return "name_containment"
    return None


def candidates_for_locations(organizations, facilities, locations):
    organizations = {org["id"]: org for org in organizations}
    cells = defaultdict(list)
    for facility in facilities:
        if facility["coordinate_status"] != "source_unverified" or facility["object_type"] == "atm":
            continue
        cells[(math.floor(facility["lat"]*100), math.floor(facility["lon"]*100))].append(facility)
    result = []
    for location in locations:
        if location["coordinate_status"] != "source_unverified":
            continue
        lat_cell, lon_cell = math.floor(location["lat"]*100), math.floor(location["lon"]*100)
        found = []
        organization = organizations[location["organization_id"]]
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for facility in cells.get((lat_cell+dy, lon_cell+dx), []):
                    evidence = names_agree(organization, facility)
                    if not evidence:
                        continue
                    distance = distance_m(location, facility)
                    threshold = 500 if facility["object_type"] == "production" else 150
                    if distance <= threshold:
                        found.append({
                            "location_id": location["id"], "vacancy_id": location["vacancy_id"],
                            "organization_id": organization["id"], "facility_id": facility["id"],
                            "distance_m": round(distance, 1), "evidence": evidence,
                            "status": "needs_review", "automatic_confirmation": False,
                            "quality_flags": list(location["quality_flags"]),
                        })
        result.extend(sorted(found, key=lambda x: x["distance_m"])[:3])
    return result


def feature_collection(rows, kind):
    features = []
    for row in rows:
        if row["coordinate_status"] != "source_unverified":
            continue
        if kind == "facility":
            fields = ("id", "name", "object_type", "organization_id", "address", "city",
                      "coordinate_status", "coordinate_method", "source_url", "source_id", "snapshot_id")
        else:
            fields = ("id", "vacancy_id", "organization_id", "facility_id", "address", "city",
                      "coordinate_status", "coordinate_source", "quality_flags", "match_status", "snapshot_id")
        features.append({"type": "Feature", "id": row["id"],
                         "geometry": {"type": "Point", "coordinates": [row["lon"], row["lat"]]},
                         "properties": {field: row.get(field) for field in fields}})
    return {"type": "FeatureCollection", "features": features}


def validate(organizations, facilities, vacancies, locations, candidates):
    errors = []
    groups = {"organizations": organizations, "facilities": facilities,
              "vacancies": vacancies, "vacancy_locations": locations}
    ids = {}
    for name, rows in groups.items():
        ids[name] = {row["id"] for row in rows}
        if len(ids[name]) != len(rows):
            errors.append(f"Duplicate id in {name}")
        for row in rows:
            if not row.get("source_id") or not row.get("snapshot_id"):
                errors.append(f"Missing provenance: {name}:{row['id']}")
            for key in ("lat", "lon", "salary_min", "salary_max", "work_places"):
                value = row.get(key)
                if value is not None and (not isinstance(value, (int, float)) or not math.isfinite(value)):
                    errors.append(f"Non-finite numeric field: {name}:{row['id']}:{key}")
    for vacancy in vacancies:
        if vacancy["organization_id"] not in ids["organizations"]:
            errors.append(f"Unknown organization for vacancy {vacancy['id']}")
    for location in locations:
        if location["vacancy_id"] not in ids["vacancies"]:
            errors.append(f"Unknown vacancy for location {location['id']}")
        if location["facility_id"] is not None and location["facility_id"] not in ids["facilities"]:
            errors.append(f"Unknown facility for location {location['id']}")
    for candidate in candidates:
        if candidate["facility_id"] not in ids["facilities"] or candidate["location_id"] not in ids["vacancy_locations"]:
            errors.append("Broken candidate reference")
        if candidate["automatic_confirmation"]:
            errors.append("Heuristic candidate marked as confirmed")
    return {"passed": not errors, "errors": errors, "counts": {name: len(rows) for name, rows in groups.items()}}


def build(root, jobs_manifest_path, osm_manifest_path):
    root = Path(root).resolve()
    config = region_config(root)
    jobs_manifest_path, osm_manifest_path = Path(jobs_manifest_path), Path(osm_manifest_path)
    jobs_manifest, osm_manifest = read_json(jobs_manifest_path), read_json(osm_manifest_path)
    if jobs_manifest["status"] == "collecting" or not jobs_manifest.get("finished_at"):
        raise ValueError("Jobs collection is still running; do not publish a moving dataset")
    if osm_manifest["status"] != "complete_selected_categories":
        raise ValueError("OSM source snapshot is not complete for selected categories")
    raw = []
    for page in jobs_manifest["pages"]:
        path = jobs_manifest_path.parent / page["file"]
        if sha256(path) != page["sha256"]:
            raise ValueError(f"Raw page checksum mismatch: {path}")
        raw.extend(item["vacancy"] for item in page_vacancies(read_json(path)))
    organizations, vacancies, locations, normalization = normalize_jobs(raw, config, jobs_manifest["id"])
    if not vacancies:
        raise ValueError("No regional vacancies; empty website dataset will not be published")
    active_orgs = {vacancy["organization_id"] for vacancy in vacancies}
    organizations = [org for org in organizations if org["id"] in active_orgs]
    facilities = read_json(root / osm_manifest["facilities_file"])
    candidates = candidates_for_locations(organizations, facilities, locations)
    validation = validate(organizations, facilities, vacancies, locations, candidates)
    if not validation["passed"]:
        raise ValueError("Dataset validation failed: " + str(validation["errors"][:10]))
    vacancy_counts = Counter(v["organization_id"] for v in vacancies)
    location_counts = Counter(loc["organization_id"] for loc in locations)
    for org in organizations:
        org["vacancy_count"] = vacancy_counts[org["id"]]
        org["reported_location_count"] = location_counts[org["id"]]
    coordinate_counts = Counter(loc["coordinate_status"] for loc in locations)
    mappable_vacancy_ids = {loc["vacancy_id"] for loc in locations if loc["coordinate_status"] == "source_unverified"}
    summary = {
        "organizations": len(organizations), "osm_facilities": len(facilities),
        "vacancies": len(vacancies), "vacancy_locations": len(locations),
        "vacancies_with_mappable_source_coordinates": len(mappable_vacancy_ids),
        "vacancies_without_mappable_coordinates": len(vacancies)-len(mappable_vacancy_ids),
        "location_coordinate_statuses": dict(coordinate_counts),
        "osm_categories": dict(Counter(f["object_type"] for f in facilities)),
        "osm_named_facilities": sum(bool(f["name"]) for f in facilities),
        "candidate_links_needing_review": len(candidates),
        "confirmed_facility_links": 0,
        "vacancy_salary_missing_both": sum(v["salary_min"] is None and v["salary_max"] is None for v in vacancies),
        "vacancy_salary_nonpositive": sum(any(v[key] is not None and v[key] <= 0 for key in ("salary_min", "salary_max")) for v in vacancies),
        "vacancy_salary_inverted_ranges": sum(v["salary_min"] is not None and v["salary_max"] is not None and v["salary_min"] > v["salary_max"] for v in vacancies),
        "duplicate_versions_removed": normalization["duplicate_versions"],
        "rejected_records": len(normalization["rejected"]),
        "organization_identity": "employers_from_vacancies_not_complete_business_register",
        "salary_metric": "raw_offer_bounds_not_actual_average_wages",
    }
    dataset_id = run_id("saratov")
    target = root / "data/processed" / dataset_id
    if target.exists():
        raise FileExistsError(target)
    target.mkdir(parents=True)
    outputs = {
        "organizations.json": organizations, "facilities.json": facilities,
        "vacancies.json": vacancies, "vacancy_locations.json": locations,
        "match_candidates.json": candidates, "summary.json": summary,
        "facilities.geojson": feature_collection(facilities, "facility"),
        "vacancy_locations.geojson": feature_collection(locations, "location"),
        "employer_profiles.json": sorted(organizations, key=lambda org: (-org["vacancy_count"], org["id"]))[:30],
        "validation.json": validation, "normalization_report.json": normalization,
    }
    for filename, value in outputs.items():
        write_json(target / filename, value)
    sources = [
        {"id": "trudvsem", "name": "Работа России", "url": jobs_manifest["source_url"],
         "snapshot_id": jobs_manifest["id"], "collection_started_at": jobs_manifest["started_at"],
         "collection_finished_at": jobs_manifest["finished_at"], "status": jobs_manifest["status"],
         "reported_totals": sorted(set(jobs_manifest["reported_totals"])),
         "records_collected": jobs_manifest["unique_records"],
         "limitations": ["Объявления одного источника, не весь рынок труда", "Сбор за интервал времени; состав и порядок объявлений могут меняться", "Координаты работодателей не проверены на местности"]},
        {"id": "openstreetmap", "name": "OpenStreetMap", "url": "https://www.openstreetmap.org/",
         "acquisition_url": osm_manifest["source_url"], "snapshot_id": osm_manifest["id"],
         "source_timestamp": osm_manifest.get("source_timestamp"), "status": osm_manifest["status"],
         "method": osm_manifest["method"], "attribution": osm_manifest["attribution"],
         "license": osm_manifest["license"], "license_url": osm_manifest["license_url"],
         "limitations": ["Выбранные категории, не полный реестр предприятий", "OSM может содержать пропуски, дубли площадок и устаревшие объекты", "Центр границ полигона не равен точному адресу входа"]},
    ]
    write_json(target / "sources.json", sources)
    manifest = {
        "schema_version": "1.0", "id": dataset_id, "built_at": utcnow(), "region": config,
        "source_snapshots": {"trudvsem": jobs_manifest["id"], "openstreetmap": osm_manifest["id"]},
        "jobs_completeness": jobs_manifest["status"], "summary": summary,
        "files": {filename: {"sha256": sha256(target / filename), "bytes": (target / filename).stat().st_size}
                  for filename in [*outputs, "sources.json"]},
        "relationships": {"organization_to_vacancy": "source_employer_identity", "location_to_osm_facility": "unconfirmed_candidates_only"},
    }
    write_json(target / "manifest.json", manifest)
    # Public export is a whitelist; raw API contacts and arbitrary OSM contact tags are not exported.
    public_root = root / "site/data"
    public = public_root / dataset_id
    public.mkdir(parents=True, exist_ok=True)
    public_files = ["organizations.json", "vacancies.json", "vacancy_locations.json", "employer_profiles.json", "summary.json", "sources.json", "facilities.geojson", "vacancy_locations.geojson"]
    for filename in public_files:
        shutil.copyfile(target / filename, public / filename)
    write_json(public_root / "manifest.json", {key: manifest[key] for key in ("schema_version", "id", "built_at", "region", "source_snapshots", "jobs_completeness", "summary", "relationships")} | {"files": {name: manifest["files"][name] | {"path": dataset_id + "/" + name} for name in public_files}})
    write_json(root / "data/processed/latest.json", {"id": dataset_id, "manifest": str((target / "manifest.json").relative_to(root))})
    write_json(root / "data/checks/latest_validation.json", validation | {"dataset_id": dataset_id, "summary": summary})
    return target, manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--jobs-manifest", required=True, type=Path)
    parser.add_argument("--osm-manifest", required=True, type=Path)
    args = parser.parse_args()
    path, manifest = build(args.root, args.jobs_manifest, args.osm_manifest)
    print({"dataset": str(path), "completeness": manifest["jobs_completeness"], "summary": manifest["summary"]})
