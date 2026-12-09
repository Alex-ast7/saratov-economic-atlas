#!/usr/bin/env python3
"""One entry point for collection, preparation, validation and local site build."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
DEFAULT_JOBS = "data/raw/trudvsem/trudvsem-20261208T184646Z/manifest.json"
DEFAULT_OSM = "data/raw/osm/osm-20261208T185308Z/manifest.json"
DEFAULT_ECONOMY = "data/raw/economy/2026-12-08-v1"
ECONOMY_FILES = (
    "investment_register.xlsx", "budget_law_2025.txt", "budget_expenses_2025.bin",
    "budget_revenues_2025.bin", "cbr_profile.html", "investment_projects.html",
    "budget_execution_2025.html", "budget_law_2025.bin",
)


def arguments(argv=None):
    parser = argparse.ArgumentParser(description="Сбор и обновление данных атласа одной командой")
    parser.add_argument("--from-saved", action="store_true", help="Не скачивать: обработать сохранённые выгрузки")
    parser.add_argument("--jobs-manifest", default=DEFAULT_JOBS, help="Манифест вакансий для --from-saved")
    parser.add_argument("--osm-manifest", default=DEFAULT_OSM, help="Манифест OSM для --from-saved")
    parser.add_argument("--economy-source", default=DEFAULT_ECONOMY, help="Папка сохранённых официальных документов")
    parser.add_argument("--allow-partial-jobs", action="store_true", help="Разрешить неполный непустой набор вакансий с сохранением статуса")
    parser.add_argument("--dry-run", action="store_true", help="Показать план без сети и изменений файлов")
    return parser.parse_args(argv)


def project_path(root, value):
    path = Path(value)
    path = (root / path).resolve() if not path.is_absolute() else path.resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Входные файлы должны находиться внутри проекта: {path}")
    return path


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def commit_outputs(root, stage, dataset_id, economy_id):
    """Install checked version folders, then switch pointers/build with rollback."""
    folders = [f"data/processed/{dataset_id}", f"data/processed/{economy_id}",
               f"site/data/{dataset_id}", f"site/data/economy/{economy_id}"]
    pointers = ["site/data/manifest.json", "site/data/economy/manifest.json",
                "data/processed/latest.json", "data/checks/latest_validation.json",
                "data/checks/economy_validation.json"]
    previous = {name: (root / name).read_bytes() if (root / name).exists() else None for name in pointers}
    installed = []
    dist = root / "site/dist"
    backup_dist = stage / "previous-dist"
    dist_installed = False
    try:
        for name in folders:
            destination = root / name
            if destination.exists():
                raise FileExistsError(f"Версия уже существует: {destination}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            installed.append(destination)
            shutil.copytree(stage / name, destination)
        for name in pointers:
            destination = root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            pending = destination.with_suffix(destination.suffix + ".update-tmp")
            shutil.copy2(stage / name, pending)
            os.replace(pending, destination)
        if dist.exists():
            os.replace(dist, backup_dist)
        os.replace(stage / "site/dist", dist)
        dist_installed = True
    except BaseException:
        for name, content in previous.items():
            destination = root / name
            if content is None:
                destination.unlink(missing_ok=True)
            else:
                destination.write_bytes(content)
            destination.with_suffix(destination.suffix + ".update-tmp").unlink(missing_ok=True)
        if dist_installed and dist.exists():
            shutil.rmtree(dist)
        if backup_dist.exists():
            os.replace(backup_dist, dist)
        for destination in installed:
            if destination.exists():
                shutil.rmtree(destination)
        raise


def update(root, args):
    root = Path(root).resolve()
    economy_source = project_path(root, args.economy_source)
    print("Официальные документы:", economy_source, flush=True)
    print("Режим:", "сохранённые выгрузки" if args.from_saved else "новые вакансии API + новые объекты Overpass", flush=True)
    print("Бюджет 2025, проекты и показатели: обработка локальных документов; новые документы не скачиваются.", flush=True)
    if args.dry_run:
        print("Вакансии:", project_path(root, args.jobs_manifest) if args.from_saved else "API → новый манифест")
        print("OSM:", project_path(root, args.osm_manifest) if args.from_saved else "Overpass → новый манифест")
        print("План: сбор/чтение → обработка → проверка → сборка сайта → замена готового набора.")
        return None
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Не найден Node.js. Установите его и перезапустите IDE.")
    for name in ECONOMY_FILES:
        if not (economy_source / name).is_file():
            raise FileNotFoundError(f"Нет исходного документа: {economy_source / name}")
    from saratov_atlas.collect_jobs import collect
    from saratov_atlas.osm_data import prepare_osm
    from saratov_atlas.build import build
    from saratov_atlas.economy import build_economy

    if args.from_saved:
        jobs_path = project_path(root, args.jobs_manifest)
        osm_path = project_path(root, args.osm_manifest)
        jobs, osm = read_json(jobs_path), read_json(osm_path)
    else:
        print("[1/6] Скачивание вакансий…", flush=True)
        jobs_path, jobs = collect(root=root)
        if jobs.get("status") != "complete_pages" and not args.allow_partial_jobs:
            raise RuntimeError(f"Сбор вакансий не завершён полностью. Манифест: {jobs_path}. "
                               "Текущий сайт не изменён. Для осознанной обработки используйте --allow-partial-jobs.")
        print("[2/6] Получение объектов OpenStreetMap…", flush=True)
        osm_path, osm = prepare_osm(root=root)
    if jobs.get("status") not in ("complete_pages", "partial") or not jobs.get("unique_records"):
        raise ValueError("Нет завершённой непустой выгрузки вакансий")
    if jobs["status"] == "partial":
        if not args.allow_partial_jobs:
            raise ValueError("Выгрузка вакансий неполная. Для неё нужен --allow-partial-jobs.")
        print("Внимание: используется неполная выгрузка; её статус сохранится в манифесте.", flush=True)
    if osm.get("status") != "complete_selected_categories":
        raise ValueError(f"Сбор OSM не завершён успешно: {osm_path}")

    (root / "data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".atlas-update-", dir=root / "data") as temporary:
        stage = Path(temporary)
        ignore = shutil.ignore_patterns(".git", ".openai", "__pycache__", ".DS_Store")
        for name in ("config", "src", "scripts"):
            shutil.copytree(root / name, stage / name, ignore=ignore)
        shutil.copytree(root / "site", stage / "site", ignore=shutil.ignore_patterns(".git", ".openai", "data", "dist", ".DS_Store"))
        economy_relative = economy_source.relative_to(root)
        shutil.copytree(economy_source, stage / economy_relative, ignore=ignore)
        facilities = project_path(root, osm["facilities_file"])
        staged_facilities = stage / facilities.relative_to(root)
        staged_facilities.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(facilities, staged_facilities)
        print("[3/6] Обработка вакансий и объектов…", flush=True)
        _, dataset = build(stage, jobs_path, osm_path)
        print("[4/6] Обработка сохранённых официальных документов…", flush=True)
        economy = build_economy(stage, stage / economy_relative)
        print("[5/6] Проверка набора и сборка сайта…", flush=True)
        subprocess.run([sys.executable, str(stage / "scripts/validate_dataset.py")], cwd=stage, check=True)
        subprocess.run([node, "build.mjs"], cwd=stage / "site", check=True)
        print("[6/6] Установка проверенных данных и сборки…", flush=True)
        commit_outputs(root, stage, dataset["id"], economy["id"])
    print("Готово. Данные и site/dist обновлены. Для просмотра запустите run.py.", flush=True)
    print("Публикация в интернете не выполнялась.", flush=True)
    return dataset["id"]


def main(argv=None):
    try:
        update(ROOT, arguments(argv))
    except KeyboardInterrupt:
        print("\nОбновление прервано.", file=sys.stderr)
        return 130
    except ModuleNotFoundError as error:
        print(f"Не хватает Python-библиотеки: {error.name}. Установите зависимости "
              "в выбранный интерпретатор: python -m pip install -r requirements.lock.txt", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"Обновление не выполнено: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
