"""
loader.py — Load and validate the app list from data/apps.json.

Validation rules:
  - Exactly 100 applications
  - IDs are integers in the range 1–100
  - IDs are unique
  - name, url_hint, and category are present (non-empty strings)
  - All 10 expected categories are represented at least once
"""

from __future__ import annotations

import json

from pydantic import ValidationError

from src.config import APPS_JSON_PATH
from src.schema import AppInput

# The 10 required categories — adjust if the assignment changes them.
REQUIRED_CATEGORIES: frozenset[str] = frozenset(
    {
        "CRM and Sales",
        "Support and Helpdesk",
        "Communications and Messaging",
        "Marketing, Ads, Email and Social",
        "Ecommerce",
        "Data, SEO and Scraping",
        "Developer, Infra and Data platforms",
        "Productivity and Project Management",
        "Finance and Fintech",
        "AI, Research and Media-native",
    }
)

EXPECTED_APP_COUNT = 100


class LoaderValidationError(ValueError):
    """Raised when the apps.json file fails business-rule validation."""


def load_apps(*, strict: bool = True) -> list[AppInput]:
    """
    Read apps.json, parse every object into an AppInput, and run
    business-rule validation.

    Args:
        strict: If True (default) raise LoaderValidationError on any
                business-rule violation.  Set to False only in tests.

    Returns:
        Ordered list of AppInput objects.

    Raises:
        FileNotFoundError: apps.json does not exist.
        json.JSONDecodeError: apps.json is not valid JSON.
        pydantic.ValidationError: a record fails schema validation.
        LoaderValidationError: business rules are violated (when strict=True).
    """
    raw: list[dict] = json.loads(APPS_JSON_PATH.read_text(encoding="utf-8"))
    apps = [AppInput.model_validate(record) for record in raw]

    if strict:
        _validate_business_rules(apps)

    return apps


def _validate_business_rules(apps: list[AppInput]) -> None:
    errors: list[str] = []

    # 1. Exactly 100 applications
    if len(apps) != EXPECTED_APP_COUNT:
        errors.append(
            f"Expected {EXPECTED_APP_COUNT} apps, got {len(apps)}."
        )

    # 2. IDs are in range 1–100
    out_of_range = [a.id for a in apps if not (1 <= a.id <= 100)]
    if out_of_range:
        errors.append(f"IDs out of range 1–100: {out_of_range}.")

    # 3. IDs are unique
    seen: set[int] = set()
    duplicates: list[int] = []
    for a in apps:
        if a.id in seen:
            duplicates.append(a.id)
        seen.add(a.id)
    if duplicates:
        errors.append(f"Duplicate IDs: {duplicates}.")

    # 4. name, url_hint, category are present (non-empty)
    missing_fields: list[str] = []
    for a in apps:
        if not a.name.strip():
            missing_fields.append(f"id={a.id}: empty name")
        if not a.url_hint.strip():
            missing_fields.append(f"id={a.id}: empty url_hint")
        if not a.category.strip():
            missing_fields.append(f"id={a.id}: empty category")
    if missing_fields:
        errors.append("Missing required fields — " + "; ".join(missing_fields))

    # 5. All 10 categories are represented
    present_categories = {a.category for a in apps}
    missing_categories = REQUIRED_CATEGORIES - present_categories
    if missing_categories:
        errors.append(
            f"Missing required categories: {sorted(missing_categories)}."
        )

    if errors:
        raise LoaderValidationError(
            "apps.json failed validation:\n" + "\n".join(f"  • {e}" for e in errors)
        )


if __name__ == "__main__":
    try:
        apps = load_apps()
        categories = sorted({a.category for a in apps})
        print(f"✓ Loaded {len(apps)} apps across {len(categories)} categories.")
        for cat in categories:
            count = sum(1 for a in apps if a.category == cat)
            print(f"  {cat}: {count}")
    except (LoaderValidationError, ValidationError, FileNotFoundError) as exc:
        print(f"✗ {exc}")
        raise SystemExit(1)
