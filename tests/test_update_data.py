import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("atlas_update", Path(__file__).resolve().parents[1] / "update_data.py")
updater = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(updater)


class UpdateDataTests(unittest.TestCase):
    def prepare(self, root):
        for name in ("config", "src", "scripts", "site"):
            (root / name).mkdir()
        source = root / updater.DEFAULT_ECONOMY
        source.mkdir(parents=True)
        for name in updater.ECONOMY_FILES:
            (source / name).write_text("fixture")
        facilities = root / "data/raw/osm/new/facilities.json"
        facilities.parent.mkdir(parents=True)
        facilities.write_text("[]")
        return {"status": "complete_selected_categories", "facilities_file": str(facilities.relative_to(root))}

    def test_dry_run_needs_no_dependencies_network_or_writes(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(updater.shutil, "which") as which:
            root = Path(folder)
            updater.update(root, updater.arguments(["--dry-run"]))
            which.assert_not_called()
            self.assertEqual(list(root.iterdir()), [])

    def test_incomplete_collection_stops_before_osm_and_processing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.prepare(root)
            with patch.object(updater.shutil, "which", return_value="node"), \
                 patch("saratov_atlas.collect_jobs.collect", return_value=(root / "manifest.json", {"status": "partial", "unique_records": 10})), \
                 patch("saratov_atlas.osm_data.prepare_osm") as osm, \
                 patch("saratov_atlas.build.build") as build:
                with self.assertRaisesRegex(RuntimeError, "не завершён полностью"):
                    updater.update(root, updater.arguments([]))
                osm.assert_not_called()
                build.assert_not_called()

    def test_processing_failure_does_not_replace_current_website(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            osm = self.prepare(root)
            manifest = root / "site/data/manifest.json"
            manifest.parent.mkdir()
            manifest.write_text('"old-data"')
            index = root / "site/dist/index.html"
            index.parent.mkdir()
            index.write_text("old-site")
            with patch.object(updater.shutil, "which", return_value="node"), \
                 patch("saratov_atlas.collect_jobs.collect", return_value=(root / "jobs.json", {"status": "complete_pages", "unique_records": 1})) as jobs_call, \
                 patch("saratov_atlas.osm_data.prepare_osm", return_value=(root / "osm.json", osm)) as osm_call, \
                 patch("saratov_atlas.build.build", side_effect=ValueError("bad source")):
                with self.assertRaisesRegex(ValueError, "bad source"):
                    updater.update(root, updater.arguments([]))
                jobs_call.assert_called_once_with(root=root.resolve())
                osm_call.assert_called_once_with(root=root.resolve())
            self.assertEqual(manifest.read_text(), '"old-data"')
            self.assertEqual(index.read_text(), "old-site")
            self.assertFalse(list((root / "data").glob(".atlas-update-*")))

    def test_install_failure_restores_pointers_and_previous_build(self):
        with tempfile.TemporaryDirectory() as folder:
            root, stage = Path(folder) / "project", Path(folder) / "stage"
            for name in ("data/processed/new", "data/processed/econ", "site/data/new", "site/data/economy/econ"):
                (stage / name).mkdir(parents=True)
                (stage / name / "value.json").write_text("{}")
            pointers = ["site/data/manifest.json", "site/data/economy/manifest.json", "data/processed/latest.json",
                        "data/checks/latest_validation.json", "data/checks/economy_validation.json"]
            for name in pointers:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text("old")
                (stage / name).parent.mkdir(parents=True, exist_ok=True)
                (stage / name).write_text("new")
            for directory, text in ((root / "site/dist", "old-site"), (stage / "site/dist", "new-site")):
                directory.mkdir()
                (directory / "index.html").write_text(text)
            replace = updater.os.replace
            def fail_new_build(source, target):
                if source == stage / "site/dist":
                    raise OSError("install failed")
                return replace(source, target)
            with patch.object(updater.os, "replace", side_effect=fail_new_build):
                with self.assertRaisesRegex(OSError, "install failed"):
                    updater.commit_outputs(root, stage, "new", "econ")
            self.assertTrue(all((root / name).read_text() == "old" for name in pointers))
            self.assertEqual((root / "site/dist/index.html").read_text(), "old-site")
            self.assertFalse((root / "site/data/new").exists())


if __name__ == "__main__":
    unittest.main()
