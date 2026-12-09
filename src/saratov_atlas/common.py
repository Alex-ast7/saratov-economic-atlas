"""Shared persistence and provenance helpers."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_id(prefix):
    return prefix + "-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def stable_id(prefix, *parts):
    value = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return prefix + ":" + hashlib.sha256(value.encode()).hexdigest()[:20]


def region_config(root=ROOT):
    return read_json(Path(root) / "config/region.json")


def page_vacancies(payload):
    if str(payload.get("status")) != "200":
        raise ValueError("API payload status is not 200")
    rows = payload.get("results", {}).get("vacancies")
    if not isinstance(rows, list):
        raise ValueError("Missing results.vacancies list")
    if any(not isinstance(row, dict) or not isinstance(row.get("vacancy"), dict) for row in rows):
        raise ValueError("Invalid vacancy envelope")
    return rows


def source_vacancy_key(v):
    if not v.get("id"):
        raise ValueError("Vacancy has no source id")
    return str(v.get("company", {}).get("companycode") or "unknown") + ":" + str(v["id"])
