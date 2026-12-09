import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from saratov_atlas.build import build, candidates_for_locations, validate, feature_collection
from saratov_atlas.collect_jobs import collect, fetch_page
from saratov_atlas.common import read_json, region_config, sha256, write_json
from saratov_atlas.normalize import city_from_address, classify_osm, normalize_jobs, number, valid_inn
from saratov_atlas.osm_data import extract_pbf, normalize_elements


def vacancy(identifier="v1"):
    return {
        "id": identifier, "region": {"region_code": "6400000000000"},
        "company": {"companycode": "c1", "inn": "7707083893", "name": "Проверочная организация", "ogrn": "test", "url": "https://example.org/company"},
        "job-name": "Проверочная должность", "salary_min": None, "salary_max": None,
        "currency": "руб.", "schedule": "Сменный график", "employment": "Полная занятость",
        "work_places": 3, "creation-date": "2026-01-01", "date_modify": "2026-12-08T12:00:00+0300",
        "vac_url": "https://example.org/vacancy", "category": {}, "requirement": {},
        "addresses": {"address": [{"location": "Саратовская область, Энгельс, улица Ленина, 1", "lat": "51.5", "lng": "46.0"}]},
        "contact_person": "Не экспортировать", "contact_list": [{"contact_value": "Не экспортировать"}],
    }


class NormalizationTests(unittest.TestCase):
    def setUp(self):
        self.config = region_config()

    def test_number_rejects_nonfinite_but_preserves_zero(self):
        for value in (None, "nan", "inf", "-inf", True):
            self.assertIsNone(number(value))
        self.assertEqual(number("0"), 0)
        self.assertEqual(number("42,5"), 42.5)

    def test_inn_checksum(self):
        self.assertTrue(valid_inn("7707083893"))
        self.assertFalse(valid_inn("7707083894"))
        self.assertFalse(valid_inn("company"))

    def test_saratov_addresses_without_city_prefix(self):
        self.assertEqual(city_from_address("Саратовская область, Энгельс, Ленина 1", self.config), "Энгельс")
        self.assertEqual(city_from_address("Саратовская область, Балаково, Ленина 1", self.config), "Балаково")
        self.assertIsNone(city_from_address("Саратовский район, неизвестное село", self.config))

    def test_preserves_identity_dates_conditions_and_source(self):
        orgs, jobs, locations, report = normalize_jobs([vacancy()], self.config, "snapshot")
        self.assertEqual(orgs[0]["inn"], "7707083893")
        self.assertEqual(jobs[0]["work_places"], 3)
        self.assertEqual(jobs[0]["schedule"], "Сменный график")
        self.assertEqual(jobs[0]["source_url"], "https://example.org/vacancy")
        self.assertEqual(jobs[0]["modified_at"], vacancy()["date_modify"])
        self.assertIsNone(jobs[0]["salary_min"])
        self.assertEqual(locations[0]["city"], "Энгельс")
        self.assertNotIn("contact_person", jobs[0])
        self.assertNotIn("contact_list", jobs[0])

    def test_all_addresses_and_unlocated_vacancies_survive(self):
        raw = vacancy()
        raw["addresses"]["address"].append({"location": "Балаково", "lat": None, "lng": None})
        _, jobs, locations, _ = normalize_jobs([raw], self.config, "snapshot")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(locations), 2)
        self.assertEqual(sorted(x["coordinate_status"] for x in locations), ["missing", "source_unverified"])
        raw["addresses"] = {}
        _, jobs, locations, _ = normalize_jobs([raw], self.config, "snapshot")
        self.assertEqual((len(jobs), len(locations)), (1, 1))
        self.assertEqual(locations[0]["coordinate_status"], "missing")

    def test_salary_anomalies_are_flagged_without_rewriting_source(self):
        raw = vacancy()
        raw.update(salary_min=80000, salary_max=40000)
        _, jobs, _, _ = normalize_jobs([raw], self.config, "snapshot")
        self.assertEqual(jobs[0]["salary_quality_flags"], ["inverted_range"])
        self.assertEqual((jobs[0]["salary_min"], jobs[0]["salary_max"]), (80000, 40000))
        raw.update(salary_min=0, salary_max=None)
        _, jobs, _, _ = normalize_jobs([raw], self.config, "snapshot")
        self.assertEqual(jobs[0]["salary_quality_flags"], ["nonpositive_bound"])

    def test_newest_duplicate_replaces_old_locations(self):
        old, new = vacancy(), vacancy()
        new["date_modify"] = "2026-12-08T13:00:00+0300"
        new["addresses"]["address"][0]["location"] = "Балаково"
        _, jobs, locations, report = normalize_jobs([old, new, old], self.config, "snapshot")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(locations), 1)
        self.assertEqual(locations[0]["city"], "Балаково")
        self.assertEqual(report["duplicate_versions"], 2)

    def test_wrong_region_is_quarantined(self):
        raw = vacancy()
        raw["region"]["region_code"] = "3100000000000"
        orgs, jobs, locations, report = normalize_jobs([raw], self.config, "snapshot")
        self.assertFalse(jobs)
        self.assertEqual(report["rejected"][0]["reason"], "region_code_mismatch")

    def test_bad_coordinate_is_retained_but_not_mapped(self):
        raw = vacancy()
        raw["addresses"]["address"][0]["lat"] = 200
        _, jobs, locations, _ = normalize_jobs([raw], self.config, "snapshot")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(locations[0]["coordinate_status"], "invalid")
        self.assertFalse(feature_collection(locations, "location")["features"])


class CollectionTests(unittest.TestCase):
    def test_api_error_cannot_become_empty_page(self):
        session = Mock()
        session.get.return_value = Mock(status_code=503)
        with patch("saratov_atlas.collect_jobs.time.sleep"):
            with self.assertRaises(RuntimeError):
                fetch_page(session, "https://example.org", 0, 100, attempts=2)
        self.assertEqual(session.get.call_count, 2)

    def test_complete_collection_and_partial_count_mismatch(self):
        for total, expected in ((1, "complete_pages"), (2, "partial")):
            with self.subTest(total=total), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "config").mkdir()
                (root / "config/region.json").write_text(json.dumps(region_config()))
                payload = {"status": "200", "meta": {"total": total}, "results": {"vacancies": [{"vacancy": vacancy()}]}}
                end = {"status": "200", "meta": {"total": total}, "results": {"vacancies": []}}
                with patch("saratov_atlas.collect_jobs.fetch_page", side_effect=[(payload, "url"), (end, "url")]), patch("saratov_atlas.collect_jobs.time.sleep"):
                    path, manifest = collect(root)
                self.assertEqual(manifest["status"], expected)
                self.assertTrue((path.parent / "page_0000.json").exists())
                self.assertEqual(manifest["unique_records"], 1)

    def test_repeated_page_is_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config/region.json").write_text(json.dumps(region_config()))
            payload = {"status": "200", "meta": {"total": 2}, "results": {"vacancies": [{"vacancy": vacancy()}]}}
            with patch("saratov_atlas.collect_jobs.fetch_page", return_value=(payload, "url")), patch("saratov_atlas.collect_jobs.time.sleep"):
                _, manifest = collect(root)
            self.assertEqual(manifest["status"], "partial")
            self.assertIn("Repeated page", manifest["errors"][0]["message"])


class OSMTests(unittest.TestCase):
    def test_factory_is_not_industrial_landuse(self):
        self.assertEqual(classify_osm({"man_made": "works"}), "production")
        self.assertIsNone(classify_osm({"landuse": "industrial"}))
        self.assertEqual(classify_osm({"amenity": "atm"}), "atm")
        self.assertIsNone(classify_osm({"shop": "vacant"}))
        self.assertIsNone(classify_osm({"man_made": "works", "abandoned": "yes"}))

    def test_stable_osm_identity_and_geometry_precision(self):
        elements = [{"type": "way", "id": 10, "center": {"lat": 51.5, "lon": 46}, "tags": {"man_made": "works", "name": "Проверочный объект"}}]
        rows, _ = normalize_elements(elements, region_config(), "snapshot")
        self.assertEqual(rows[0]["id"], "osm:way:10")
        self.assertEqual(rows[0]["coordinate_method"], "osm_bounds_center")
        self.assertIsNone(rows[0]["organization_id"])

    def test_local_osm_reader_handles_nodes_and_polygons(self):
        xml = '''<osm version="0.6" generator="unit-test">
<node id="1" lat="51.5" lon="46.0" version="1" timestamp="2026-01-01T00:00:00Z"><tag k="amenity" v="bank"/></node>
<node id="2" lat="51.50" lon="46.01" version="1"/><node id="3" lat="51.51" lon="46.01" version="1"/>
<node id="4" lat="51.51" lon="46.02" version="1"/><node id="5" lat="51.50" lon="46.02" version="1"/>
<way id="10" version="1" timestamp="2026-01-01T00:00:00Z"><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="5"/><nd ref="2"/><tag k="man_made" v="works"/></way></osm>'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.osm"
            path.write_text(xml)
            elements, report = extract_pbf(path, region_config())
        self.assertEqual({(e["type"], e["id"]) for e in elements}, {("node", 1), ("way", 10)})
        self.assertEqual(next(e for e in elements if e["type"] == "way")["coordinate_method"], "point_on_osm_polygon")

    def test_matching_never_confirms_and_excludes_atms(self):
        orgs, jobs, locations, _ = normalize_jobs([vacancy()], region_config(), "snapshot")
        element = {"type": "node", "id": 1, "lat": 51.5, "lon": 46, "tags": {"amenity": "bank", "name": "Проверочная организация"}}
        facilities, _ = normalize_elements([element], region_config(), "snapshot")
        matches = candidates_for_locations(orgs, facilities, locations)
        self.assertEqual(len(matches), 1)
        self.assertFalse(matches[0]["automatic_confirmation"])
        self.assertIsNone(locations[0]["facility_id"])
        facilities[0]["object_type"] = "atm"
        self.assertFalse(candidates_for_locations(orgs, facilities, locations))

    def test_validator_rejects_broken_references_and_nonfinite_values(self):
        orgs, jobs, locations, _ = normalize_jobs([vacancy()], region_config(), "snapshot")
        self.assertTrue(validate(orgs, [], jobs, locations, [])["passed"])
        jobs[0]["organization_id"] = "missing"
        jobs[0]["salary_min"] = math.inf
        result = validate(orgs, [], jobs, locations, [])
        self.assertFalse(result["passed"])
        self.assertEqual(len(result["errors"]), 2)


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        write_json(self.root / "config/region.json", region_config())
        self.jobs = self.root / "data/raw/trudvsem/test/manifest.json"
        page = self.jobs.parent / "page_0000.json"
        write_json(page, {"status": "200", "results": {"vacancies": [{"vacancy": vacancy()}]}})
        write_json(self.jobs, {"id": "jobs-test", "status": "complete_pages", "started_at": "2026-12-08T00:00:00Z",
                              "finished_at": "2026-12-08T00:01:00Z", "source_url": "https://example.org/jobs",
                              "unique_records": 1, "reported_totals": [1],
                              "pages": [{"file": page.name, "sha256": sha256(page)}]})
        self.osm = self.root / "data/raw/osm/test/manifest.json"
        facilities, _ = normalize_elements([{"type": "node", "id": 1, "lat": 51.5, "lon": 46,
                                            "tags": {"man_made": "works", "name": "Проверочная организация"}}], region_config(), "osm-test")
        write_json(self.osm.parent / "facilities.json", facilities)
        write_json(self.osm, {"id": "osm-test", "status": "complete_selected_categories", "facilities_file": "data/raw/osm/test/facilities.json",
                             "source_url": "https://example.org/osm", "method": "test", "attribution": "OSM contributors",
                             "license": "ODbL-1.0", "license_url": "https://www.openstreetmap.org/copyright"})

    def tearDown(self):
        self.temp.cleanup()

    def test_end_to_end_exports_null_salary_and_unconfirmed_links(self):
        folder, manifest = build(self.root, self.jobs, self.osm)
        self.assertEqual(manifest["summary"]["vacancies"], 1)
        self.assertTrue(read_json(folder / "validation.json")["passed"])
        self.assertIsNone(read_json(folder / "vacancies.json")[0]["salary_min"])
        self.assertEqual(read_json(folder / "match_candidates.json")[0]["status"], "needs_review")
        self.assertIsNone(read_json(folder / "vacancy_locations.json")[0]["facility_id"])
        for filename, metadata in manifest["files"].items():
            self.assertEqual(sha256(folder / filename), metadata["sha256"])
        public_manifest = read_json(self.root / "site/data/manifest.json")
        exported = (self.root / "site/data" / public_manifest["files"]["vacancies.json"]["path"]).read_text()
        self.assertNotIn("contact_person", exported)
        self.assertNotIn("Не экспортировать", exported)

    def test_running_collection_is_not_published(self):
        manifest = read_json(self.jobs)
        manifest["status"] = "collecting"
        write_json(self.jobs, manifest)
        with self.assertRaisesRegex(ValueError, "still running"):
            build(self.root, self.jobs, self.osm)
        self.assertFalse((self.root / "data/processed/latest.json").exists())

    def test_tampered_page_is_not_published(self):
        write_json(self.jobs.parent / "page_0000.json", {})
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            build(self.root, self.jobs, self.osm)
        self.assertFalse((self.root / "data/processed/latest.json").exists())


if __name__ == "__main__":
    unittest.main()
