#!/usr/bin/env python3
"""Validate references, hashes and map coordinates of an exported snapshot."""
import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from saratov_atlas.build import validate
from saratov_atlas.common import ROOT, read_json, sha256


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    manifest_path = args.manifest or ROOT / read_json(ROOT / "data/processed/latest.json")["manifest"]
    folder = manifest_path.parent
    manifest = read_json(manifest_path)
    errors = []
    for filename, expected in manifest["files"].items():
        path = folder / filename
        if not path.exists() or sha256(path) != expected["sha256"]:
            errors.append(f"File checksum mismatch: {filename}")
    if errors:
        print({"passed": False, "errors": errors})
        return 1
    result = validate(*[read_json(folder / name) for name in (
        "organizations.json", "facilities.json", "vacancies.json", "vacancy_locations.json", "match_candidates.json")])
    for name in ("facilities.geojson", "vacancy_locations.geojson"):
        features = read_json(folder / name)["features"]
        for feature in features:
            lon, lat = feature["geometry"]["coordinates"]
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                errors.append(f"Invalid map coordinate: {feature['id']}")
    for filename, metadata in read_json(ROOT / "site/data/manifest.json")["files"].items():
        if sha256(ROOT / "site/data" / metadata["path"]) != manifest["files"][filename]["sha256"]:
            errors.append(f"Public export differs: {filename}")
    result["errors"].extend(errors)
    result["passed"] = not result["errors"]
    print(result)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
