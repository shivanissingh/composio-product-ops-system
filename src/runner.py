"""
runner.py — Async pipeline runner for the app research system.

Usage (full batch):
    python -m src.runner

Usage (smoke test — 3 specific apps):
    python -m src.runner --smoke-test

Usage (specific app IDs):
    python -m src.runner --ids 81 21 61

Usage (force rerun already-completed apps):
    python -m src.runner --force

Usage (force rerun specific IDs):
    python -m src.runner --ids 81 21 61 --force

Restartability:
    Results are written to data/first_pass_results.jsonl incrementally.
    On restart without --force, already-completed app IDs are skipped.

Failed IDs (all retries exhausted, low-confidence fallback written) are
additionally logged to data/failed_ids.txt for easy re-running.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

from src.agent import research_app
from src.config import (
    APPS_JSON_PATH,
    FIRST_PASS_RESULTS_PATH,
    MAX_CONCURRENT,
    ensure_output_dirs,
)
from src.loader import load_apps
from src.schema import AppResearch

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("runner")

# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------
FAILED_IDS_PATH = APPS_JSON_PATH.parent / "failed_ids.txt"


def _load_completed_ids(path: Path) -> set[int]:
    """Return the set of app IDs already written to first_pass_results.jsonl."""
    completed: set[int] = set()
    if not path.exists():
        return completed
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
                # The app_name is stored; we match by id stored in the record
                app_id = record.get("_id")
                if app_id is not None:
                    completed.add(int(app_id))
            except (json.JSONDecodeError, KeyError, TypeError):
                continue
    return completed


def _write_result(
    fh,  # open file handle, write mode, append
    app_id: int,
    result: AppResearch,
) -> None:
    """Serialise one AppResearch record and flush immediately."""
    record = result.model_dump(mode="json")
    record["_id"] = app_id  # preserve original numeric ID for restartability
    line = json.dumps(record, ensure_ascii=False)
    fh.write(line + "\n")
    fh.flush()


def _append_failed_id(app_id: int) -> None:
    with FAILED_IDS_PATH.open("a", encoding="utf-8") as fh:
        fh.write(f"{app_id}\n")


# ---------------------------------------------------------------------------
# Core async worker
# ---------------------------------------------------------------------------

async def _research_with_semaphore(
    semaphore: asyncio.Semaphore,
    app: dict,
    results_fh,
    counters: dict,
) -> None:
    """Run research for one app under the concurrency semaphore."""
    async with semaphore:
        app_id = app["id"]
        app_name = app["name"]
        t0 = time.monotonic()
        logger.info("▶ Starting [%d] %s", app_id, app_name)

        result = await research_app(app)

        elapsed = time.monotonic() - t0
        _write_result(results_fh, app_id, result)

        if result.confidence == "Low" and result.human_review_required:
            counters["failed"] += 1
            _append_failed_id(app_id)
            logger.warning(
                "✗ [%d] %-30s  confidence=%-6s  %.1fs  (→ failed_ids.txt)",
                app_id, app_name, result.confidence, elapsed,
            )
        else:
            counters["done"] += 1
            logger.info(
                "✓ [%d] %-30s  confidence=%-6s  %.1fs",
                app_id, app_name, result.confidence, elapsed,
            )

        total = counters["done"] + counters["failed"] + counters["skipped"]
        logger.info(
            "  Progress: %d done, %d failed, %d skipped / %d total",
            counters["done"], counters["failed"], counters["skipped"], counters["total"],
        )


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

async def run_pipeline(
    app_ids: list[int] | None = None,
    force: bool = False,
) -> None:
    """
    Run the research pipeline.

    Args:
        app_ids: If provided, only process these IDs (for smoke test / selective runs).
        force:   If True, re-research apps that already have results.
    """
    ensure_output_dirs()

    apps = load_apps()
    if app_ids is not None:
        apps = [a for a in apps if a.id in set(app_ids)]
        if not apps:
            logger.error("None of the requested IDs found in apps.json: %s", app_ids)
            sys.exit(1)

    completed_ids = _load_completed_ids(FIRST_PASS_RESULTS_PATH) if not force else set()

    pending = [a for a in apps if a.id not in completed_ids]
    skipped = [a for a in apps if a.id in completed_ids]

    counters = {
        "done": 0,
        "failed": 0,
        "skipped": len(skipped),
        "total": len(apps),
    }

    logger.info(
        "Pipeline start — %d total, %d pending, %d already done (skipped)",
        len(apps), len(pending), len(skipped),
    )

    if not pending:
        logger.info("Nothing to do. Use --force to re-research completed apps.")
        return

    semaphore = asyncio.Semaphore(MAX_CONCURRENT)

    # Open results file in append mode — safe for restartability
    with FIRST_PASS_RESULTS_PATH.open("a", encoding="utf-8") as results_fh:
        for app in pending:
            await _research_with_semaphore(
                semaphore,
                app.model_dump(),
                results_fh,
                counters,
            )

    logger.info(
        "Pipeline complete — %d done, %d failed, %d skipped",
        counters["done"], counters["failed"], counters["skipped"],
    )

    if counters["failed"]:
        logger.warning(
            "%d apps logged to %s — re-run with --ids to retry.",
            counters["failed"],
            FAILED_IDS_PATH,
        )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

_SMOKE_TEST_NAMES = {"Stripe", "Slack", "GitHub"}


def _find_smoke_test_ids(apps) -> list[int]:
    ids = [a.id for a in apps if a.name in _SMOKE_TEST_NAMES]
    if len(ids) != len(_SMOKE_TEST_NAMES):
        found = {a.name for a in apps if a.name in _SMOKE_TEST_NAMES}
        missing = _SMOKE_TEST_NAMES - found
        logger.warning("Smoke-test apps not found in dataset: %s", missing)
    return ids


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.runner",
        description="App integration research pipeline",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Run only Stripe, Slack, GitHub (3-app smoke test).",
    )
    parser.add_argument(
        "--ids",
        nargs="+",
        type=int,
        metavar="ID",
        help="Run only specific app IDs.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-research apps that already have results in first_pass_results.jsonl.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    # Resolve which IDs to run
    if args.smoke_test and args.ids:
        logger.error("--smoke-test and --ids are mutually exclusive.")
        sys.exit(1)

    if args.smoke_test:
        apps = load_apps()
        app_ids = _find_smoke_test_ids(apps)
        logger.info("Smoke test — running %d apps: %s", len(app_ids), app_ids)
    elif args.ids:
        app_ids = args.ids
        logger.info("Selective run — IDs: %s", app_ids)
    else:
        app_ids = None  # all 100
        logger.info("Full batch — all 100 apps")

    asyncio.run(run_pipeline(app_ids=app_ids, force=args.force))


if __name__ == "__main__":
    main()
