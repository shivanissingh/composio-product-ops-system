"""
config.py — Central configuration for the research pipeline.

All tuneable knobs live here so individual modules never hard-code values.
Output directories are NOT created as an import-time side effect;
call ensure_output_dirs() explicitly from the runner.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Load .env (no-op if already set in the environment)
# ---------------------------------------------------------------------------
load_dotenv()

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

APPS_JSON_PATH = DATA_DIR / "apps.json"

# --- Persistence paths (created by ensure_output_dirs, not at import time) --
FIRST_PASS_RESULTS_PATH = DATA_DIR / "first_pass_results.jsonl"
VERIFICATION_SAMPLE_PATH = DATA_DIR / "verification_sample.json"
VERIFICATION_DETAILS_PATH = DATA_DIR / "verification_details.json"
VERIFICATION_REPORT_PATH = DATA_DIR / "verification_report.json"
FINAL_RESULTS_PATH = DATA_DIR / "final_results.jsonl"
ANALYSIS_PATH = DATA_DIR / "analysis.json"


def ensure_output_dirs() -> None:
    """
    Create all required output directories.
    Call this explicitly from the pipeline runner — never at import time.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Gemini model — must be set via GEMINI_MODEL env var, never hard-coded
# ---------------------------------------------------------------------------
GEMINI_MODEL: str = os.environ["GEMINI_MODEL"]  # raises KeyError if unset

GEMINI_API_KEY: str = os.environ["GEMINI_API_KEY"]  # raises KeyError if unset

# ---------------------------------------------------------------------------
# Concurrency & reliability
# ---------------------------------------------------------------------------
MAX_CONCURRENT: int = int(os.getenv("MAX_CONCURRENT", "5"))
MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "2"))
REQUEST_TIMEOUT: int = int(os.getenv("REQUEST_TIMEOUT", "120"))
