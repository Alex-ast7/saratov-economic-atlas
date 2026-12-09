"""Checkpointed sequential API collection. Errors never mean end of data."""
import argparse
import time
from pathlib import Path
import requests
from .common import ROOT, page_vacancies, read_json, region_config, run_id, sha256, source_vacancy_key, utcnow, write_json


def fetch_page(session, url, offset, page_size, attempts=4):
    last = None
    for attempt in range(attempts):
        try:
            response = session.get(url, params={"offset": offset, "limit": page_size}, timeout=(15, 45))
            if response.status_code == 429 or response.status_code >= 500:
                raise requests.HTTPError(f"Temporary HTTP {response.status_code}")
            response.raise_for_status()
            payload = response.json()
            page_vacancies(payload)
            return payload, response.url
        except (requests.RequestException, ValueError) as error:
            last = error
            if isinstance(error, requests.HTTPError) and error.response is not None and 400 <= error.response.status_code < 500 and error.response.status_code != 429:
                break
            if attempt + 1 < attempts:
                time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"Page {offset} failed after retries: {last}")


def collect(root=ROOT, delay=1.0, page_size=100, max_pages=200, resume=None):
    config = region_config(root)
    url = "https://opendata.trudvsem.ru/api/v1/vacancies/region/" + config["trudvsem_code"]
    if resume:
        manifest_path = Path(resume)
        manifest = read_json(manifest_path)
        if manifest["status"] == "complete_pages":
            return manifest_path, manifest
        if manifest["source_url"] != url or manifest["page_size"] != page_size:
            raise ValueError("Resume configuration differs from original snapshot")
    else:
        snapshot = run_id("trudvsem")
        manifest_path = Path(root) / "data/raw/trudvsem" / snapshot / "manifest.json"
        if manifest_path.exists():
            raise FileExistsError(manifest_path)
        manifest = {
            "id": snapshot, "source_id": "trudvsem", "source_url": url,
            "region_id": config["id"], "started_at": utcnow(), "finished_at": None,
            "page_size": page_size, "status": "collecting", "pages": [], "errors": [],
            "reported_totals": [], "unique_records": 0,
            "consistency": "rolling_collection_not_transactional_snapshot",
        }
    session = requests.Session()
    session.headers["User-Agent"] = "SaratovEconomicAtlas/0.1 academic data collection"
    seen = set()
    fingerprints = set()
    for entry in manifest["pages"]:
        path = manifest_path.parent / entry["file"]
        if sha256(path) != entry["sha256"]:
            raise ValueError(f"Raw page checksum mismatch: {path}")
        rows = page_vacancies(read_json(path))
        keys = [source_vacancy_key(row["vacancy"]) for row in rows]
        seen.update(keys)
        if keys:
            fingerprints.add(tuple(keys))
    manifest["status"] = "collecting"
    write_json(manifest_path, manifest)
    ended = False
    try:
        for offset in range(len(manifest["pages"]), max_pages):
            if offset:
                time.sleep(delay)
            payload, actual_url = fetch_page(session, url, offset, page_size)
            rows = page_vacancies(payload)
            keys = [source_vacancy_key(row["vacancy"]) for row in rows]
            if keys and tuple(keys) in fingerprints:
                raise RuntimeError(f"Repeated page at offset={offset}; pagination cannot be trusted")
            if keys:
                fingerprints.add(tuple(keys))
            path = manifest_path.parent / f"page_{offset:04d}.json"
            write_json(path, payload)
            total = payload.get("meta", {}).get("total")
            if isinstance(total, int):
                manifest["reported_totals"].append(total)
            seen.update(keys)
            manifest["pages"].append({
                "offset": offset, "file": path.name, "url": actual_url,
                "retrieved_at": utcnow(), "records": len(rows), "sha256": sha256(path),
                "reported_total": total,
            })
            manifest["unique_records"] = len(seen)
            write_json(manifest_path, manifest)
            print(f"page={offset} received={len(rows)} unique={len(seen)} reported={total}", flush=True)
            if not rows:
                ended = True
                break
    except (Exception, KeyboardInterrupt) as error:
        manifest["errors"].append({"at": utcnow(), "message": str(error), "failed_offset": len(manifest["pages"])})
    finally:
        session.close()
        maximum = max(manifest["reported_totals"], default=None)
        manifest["status"] = "complete_pages" if ended and maximum is not None and len(seen) >= maximum else "partial"
        manifest["ended_with_empty_page"] = ended
        manifest["count_difference_from_max_reported"] = len(seen) - maximum if maximum is not None else None
        manifest["finished_at"] = utcnow()
        write_json(manifest_path, manifest)
    return manifest_path, manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--delay", type=float, default=1)
    parser.add_argument("--max-pages", type=int, default=200)
    parser.add_argument("--resume", type=Path)
    args = parser.parse_args()
    path, result = collect(args.root, args.delay, max_pages=args.max_pages, resume=args.resume)
    print(f"manifest={path}\nstatus={result['status']} records={result['unique_records']}", flush=True)
    return 0 if result["status"] == "complete_pages" else 2
