"""Loss-aware normalization; no geocoding and no inferred employment facts."""
import math
import re
from collections import Counter
from .common import stable_id


def text(value):
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(str(value).replace(",", "."))
        return value if math.isfinite(value) else None
    except (ValueError, TypeError):
        return None


def valid_inn(value):
    value = str(value or "").strip()
    if not value.isdigit() or len(value) not in (10, 12):
        return False
    digits = [int(x) for x in value]
    check = lambda weights: sum(a * b for a, b in zip(weights, digits)) % 11 % 10
    if len(value) == 10:
        return check([2,4,10,3,5,9,4,6,8]) == digits[9]
    return check([7,2,4,10,3,5,9,4,6,8]) == digits[10] and check([3,7,2,4,10,3,5,9,4,6,8]) == digits[11]


def normalized_name(value):
    value = str(value or "").lower().replace("ё", "е")
    value = re.sub(r"\b(ооо|пао|оао|зао|ао|ип)\b", " ", value)
    return " ".join(re.findall(r"[а-яa-z0-9]+", value))


def city_from_address(address, config):
    value = (address or "").replace("ё", "е").lower()
    for city in sorted(config["address_city_lexicon"], key=len, reverse=True):
        if re.search(r"(?<![а-яa-z])" + re.escape(city.lower().replace("ё", "е")) + r"(?![а-яa-z])", value):
            return city
    return None


def coordinate_status(lat, lon, config):
    if lat is None or lon is None:
        return "missing"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return "invalid"
    west, south, east, north = config["coordinate_sanity_bbox"]
    if not (west <= lon <= east and south <= lat <= north):
        return "outside_region_bbox"
    return "source_unverified"


def normalize_jobs(raw_vacancies, config, snapshot_id):
    organizations, vacancies, locations, rejected = {}, {}, {}, []
    org_names = {}
    duplicate_versions = 0
    for raw in raw_vacancies:
        if str(raw.get("region", {}).get("region_code")) != config["trudvsem_code"]:
            rejected.append({"source_id": raw.get("id"), "reason": "region_code_mismatch"})
            continue
        company = raw.get("company") or {}
        company_code = text(company.get("companycode")) or "unknown"
        source_id = text(raw.get("id"))
        if not source_id:
            rejected.append({"source_id": None, "reason": "missing_vacancy_id"})
            continue
        vacancy_id = "trudvsem:" + company_code + ":" + source_id
        modified = text(raw.get("date_modify"))
        if vacancy_id in vacancies:
            duplicate_versions += 1
            if (modified or "") <= (vacancies[vacancy_id]["modified_at"] or ""):
                continue
            for key in [key for key, loc in locations.items() if loc["vacancy_id"] == vacancy_id]:
                del locations[key]
        inn_raw = text(company.get("inn"))
        inn = inn_raw if valid_inn(inn_raw) else None
        org_id = "org:inn:" + inn if inn else "org:trudvsem:" + company_code
        if company_code == "unknown" and not inn:
            org_id = stable_id("org:source_label", company.get("name"), company.get("ogrn"))
        if org_id not in organizations:
            organizations[org_id] = {
                "id": org_id, "name": text(company.get("name")),
                "name_status": "employer_label_from_source_not_verified_legal_name",
                "inn": inn, "inn_raw": inn_raw,
                "inn_status": "checksum_valid" if inn else "missing_or_invalid",
                "ogrn": text(company.get("ogrn")), "aliases": [],
                "source_company_ids": [], "source_urls": [],
                "source_id": "trudvsem", "snapshot_id": snapshot_id,
                "region_id": config["id"],
                "region_scope": "has_vacancies_in_region_not_necessarily_registered_here",
            }
            org_names[org_id] = Counter()
        org = organizations[org_id]
        if company.get("name"):
            org_names[org_id][str(company["name"])] += 1
        if company_code not in org["source_company_ids"]:
            org["source_company_ids"].append(company_code)
        company_url = text(company.get("url"))
        if company_url and company_url not in org["source_urls"]:
            org["source_urls"].append(company_url)
        requirement = raw.get("requirement") or {}
        category = raw.get("category") or {}
        salary_min, salary_max = number(raw.get("salary_min")), number(raw.get("salary_max"))
        salary_flags = []
        if salary_min is None and salary_max is None:
            salary_flags.append("missing_both_bounds")
        if any(value is not None and value <= 0 for value in (salary_min, salary_max)):
            salary_flags.append("nonpositive_bound")
        if salary_min is not None and salary_max is not None and salary_min > salary_max:
            salary_flags.append("inverted_range")
        vacancies[vacancy_id] = {
            "id": vacancy_id, "source_id": "trudvsem", "source_record_id": source_id,
            "source_company_id": company_code, "organization_id": org_id,
            "employer_name": text(company.get("name")), "job_name": text(raw.get("job-name")),
            "salary_text": text(raw.get("salary")), "salary_min": salary_min,
            "salary_max": salary_max, "salary_quality_flags": salary_flags, "currency_raw": text(raw.get("currency")),
            "currency": "RUB" if "руб" in str(raw.get("currency", "")).lower() else None,
            "salary_period": "not_explicitly_normalized", "salary_tax_basis": "unknown",
            "work_places": number(raw.get("work_places")), "employment": text(raw.get("employment")),
            "schedule": text(raw.get("schedule")), "experience_raw": requirement.get("experience"),
            "education": text(requirement.get("education")), "requirements": text(raw.get("requirements")),
            "duties": text(raw.get("duty")), "category": text(category.get("specialisation")),
            "category_method": "source_category_not_organization_okved",
            "created_at": text(raw.get("creation-date")), "modified_at": modified,
            "source_url": text(raw.get("vac_url")), "snapshot_id": snapshot_id,
            "region_id": config["id"],
        }
        addresses = (raw.get("addresses") or {}).get("address") or [{}]
        for address in addresses:
            address_text = text(address.get("location"))
            lat, lon = number(address.get("lat")), number(address.get("lng"))
            location_id = stable_id("vacancy_location", vacancy_id, address_text, lat, lon)
            flags = []
            if re.search(r"место работы|доставк|вахт|удален|удалён", address_text or "", re.I):
                flags.append("address_may_describe_transport_or_alternative_workplace")
            locations[location_id] = {
                "id": location_id, "vacancy_id": vacancy_id, "organization_id": org_id,
                "facility_id": None, "match_status": "unmatched",
                "address": address_text, "lat": lat, "lon": lon,
                "city": city_from_address(address_text, config), "city_method": "address_lexicon",
                "coordinate_status": coordinate_status(lat, lon, config),
                "coordinate_source": "trudvsem_address", "quality_flags": flags,
                "source_id": "trudvsem", "snapshot_id": snapshot_id,
            }
    for org_id, org in organizations.items():
        org["aliases"] = sorted(org_names[org_id])
        if org_names[org_id]:
            org["name"] = org_names[org_id].most_common(1)[0][0]
    return list(organizations.values()), list(vacancies.values()), list(locations.values()), {"rejected": rejected, "duplicate_versions": duplicate_versions}


def classify_osm(tags):
    if any(tags.get(key) in ("yes", "true", "1") for key in ("disused", "abandoned", "demolished")):
        return None
    if tags.get("amenity") == "atm":
        return "atm"
    if tags.get("amenity") == "bank":
        return "bank"
    if tags.get("man_made") == "works" or tags.get("industrial") not in (None, "no", "yes"):
        return "production"
    if tags.get("shop") in ("beauty", "hairdresser", "massage", "laundry", "dry_cleaning", "tailor"):
        return "services"
    if tags.get("amenity") in ("restaurant", "cafe", "fast_food", "bar", "pub", "food_court"):
        return "food_services"
    if tags.get("shop") and tags["shop"] not in ("vacant", "no", "closed", "disused"):
        return "retail"
    if tags.get("craft") and tags["craft"] not in ("no", "vacant"):
        return "services"
    return None
