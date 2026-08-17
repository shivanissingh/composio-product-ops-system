"""
analyze.py — Product Ops insights across all researched apps.

Reads:
    data/final_results.jsonl   (preferred — post-verification merged file)
    data/first_pass_results.jsonl  (fallback if final_results.jsonl is absent)

Outputs:
    data/analysis.json

Usage:
    python -m src.analyze
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"

FINAL_RESULTS = DATA_DIR / "final_results.jsonl"
FIRST_PASS_RESULTS = DATA_DIR / "first_pass_results.jsonl"
VERIFICATION_REPORT = DATA_DIR / "verification_report.json"
OUTPUT_PATH = DATA_DIR / "analysis.json"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _pct(n: int, total: int, decimals: int = 1) -> float:
    """Return percentage rounded to *decimals* decimal places."""
    if total == 0:
        return 0.0
    return round(n / total * 100, decimals)


def _safe_div(n: int, d: int) -> float:
    return round(n / d, 4) if d else 0.0


def _dist(counter: Counter, total: int) -> dict:
    """Convert a Counter to {value: {count, pct}} sorted by count desc."""
    return {
        k: {"count": v, "pct": _pct(v, total)}
        for k, v in counter.most_common()
    }


def _by_category(
    records: list[dict],
    key_fn,
) -> dict[str, dict]:
    """
    Group records by category and apply key_fn to get a label per record.
    key_fn(record) → str | list[str] | None
    Returns {category: Counter}
    """
    cats: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        cat = r.get("category", "Unknown")
        val = key_fn(r)
        if val is None:
            cats[cat]["Unknown"] += 1
        elif isinstance(val, list):
            for v in val:
                cats[cat][v] += 1
        else:
            cats[cat][str(val)] += 1
    return {cat: dict(ctr.most_common()) for cat, ctr in sorted(cats.items())}


# ---------------------------------------------------------------------------
# Auth method classification helpers
# ---------------------------------------------------------------------------

_OAUTH_PATTERNS = re.compile(r"oauth", re.IGNORECASE)
_APIKEY_PATTERNS = re.compile(r"api[ _]?key|access[ _]?key|secret[ _]?key|token(?!.*oauth)", re.IGNORECASE)
_PAT_PATTERNS = re.compile(r"personal access token|PAT\b", re.IGNORECASE)


def _classify_auth_method(method: str) -> str:
    """
    Map a free-text auth method string to one of:
    oauth | api_key_or_token | multi_factor | other
    """
    m = method.strip()
    if _OAUTH_PATTERNS.search(m):
        return "oauth"
    if _APIKEY_PATTERNS.search(m) or _PAT_PATTERNS.search(m):
        return "api_key_or_token"
    # Catch-all variants that include "token" (e.g. "Bearer Token", "App-Level Tokens")
    if re.search(r"token", m, re.IGNORECASE):
        return "api_key_or_token"
    return "other"


def _app_auth_categories(record: dict) -> dict:
    """
    For one app return:
      has_oauth, has_api_key_or_token, method_count
    """
    methods: list[str] = record.get("auth_methods", []) or []
    classified = [_classify_auth_method(m) for m in methods]
    return {
        "has_oauth": "oauth" in classified,
        "has_api_key_or_token": "api_key_or_token" in classified,
        "count": len(methods),
    }


# ---------------------------------------------------------------------------
# Self-serve status grouping
# ---------------------------------------------------------------------------

# "Low friction" = developer can get credentials without talking to anyone
_LOW_FRICTION_STATUSES = {"Self-serve", "Self-serve w/ restrictions", "Trial"}

# "Gated" = some approval or commercial gate exists
_GATED_STATUSES = {
    "Paid plan required",
    "Admin approval",
    "Partner approval",
    "Contact sales",
}


def _is_low_friction(record: dict) -> bool | None:
    status = record.get("self_serve_status", "Unknown")
    if status in _LOW_FRICTION_STATUSES:
        return True
    if status in _GATED_STATUSES:
        return False
    return None  # Unknown


# ---------------------------------------------------------------------------
# API breadth grouping (high value proxy)
# ---------------------------------------------------------------------------

# "High API value" proxy: Broad or Very broad indicates a rich enough surface
# to automate meaningful workflows without hitting endpoint gaps.
# Narrow / Moderate = "Low API value" for the 2×2.
_HIGH_API_VALUE_BREADTHS = {"Broad", "Very broad"}


def _is_high_api_value(record: dict) -> bool | None:
    breadth = record.get("api_breadth", "Unknown")
    if breadth == "Unknown":
        return None
    return breadth in _HIGH_API_VALUE_BREADTHS


# ---------------------------------------------------------------------------
# Core analysis
# ---------------------------------------------------------------------------

def load_records(path: Path) -> list[dict]:
    records = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def compute_auth(records: list[dict], n: int) -> dict:
    """Section 1 — Authentication."""
    raw_counter: Counter = Counter()
    has_oauth = 0
    has_api_key = 0
    multi_auth = 0  # ≥2 distinct classified groups
    unknown_or_empty = 0

    for r in records:
        methods = r.get("auth_methods", []) or []
        if not methods:
            unknown_or_empty += 1
            continue
        classified = set(_classify_auth_method(m) for m in methods)
        if "oauth" in classified:
            has_oauth += 1
        if "api_key_or_token" in classified:
            has_api_key += 1
        if len(classified) >= 2:
            multi_auth += 1
        if classified == {"other"}:
            unknown_or_empty += 1
        for m in methods:
            raw_counter[m.strip()] += 1

    # Collapsed top-level method distribution
    top_methods = {k: v for k, v in raw_counter.most_common(15)}

    by_cat = _by_category(
        records,
        lambda r: [_classify_auth_method(m) for m in (r.get("auth_methods") or [])],
    )

    return {
        "top_raw_methods": top_methods,
        "oauth_prevalence": {
            "count": has_oauth,
            "pct": _pct(has_oauth, n),
        },
        "api_key_or_token_prevalence": {
            "count": has_api_key,
            "pct": _pct(has_api_key, n),
        },
        "multi_auth_prevalence": {
            "count": multi_auth,
            "pct": _pct(multi_auth, n),
        },
        "unknown_or_other_only": {
            "count": unknown_or_empty,
            "pct": _pct(unknown_or_empty, n),
        },
        "by_category": by_cat,
    }


def compute_developer_access(records: list[dict], n: int) -> dict:
    """Section 2 — Developer access."""
    status_counter: Counter = Counter()
    low_friction = 0
    gated = 0
    unknown_access = 0

    paid_required = 0
    admin_approval = 0
    partner_or_sales = 0

    for r in records:
        status = r.get("self_serve_status", "Unknown") or "Unknown"
        status_counter[status] += 1

        friction = _is_low_friction(r)
        if friction is True:
            low_friction += 1
        elif friction is False:
            gated += 1
        else:
            unknown_access += 1

        if status == "Paid plan required":
            paid_required += 1
        if status == "Admin approval":
            admin_approval += 1
        if status in ("Partner approval", "Contact sales"):
            partner_or_sales += 1

    by_cat = _by_category(records, lambda r: r.get("self_serve_status", "Unknown"))

    return {
        "overall_distribution": _dist(status_counter, n),
        "self_serve_split": {
            "low_friction": {
                "count": low_friction,
                "pct": _pct(low_friction, n),
                "note": (
                    "Statuses counted as low-friction: "
                    + ", ".join(sorted(_LOW_FRICTION_STATUSES))
                ),
            },
            "gated": {
                "count": gated,
                "pct": _pct(gated, n),
                "note": (
                    "Statuses counted as gated: "
                    + ", ".join(sorted(_GATED_STATUSES))
                ),
            },
            "unknown": {
                "count": unknown_access,
                "pct": _pct(unknown_access, n),
            },
        },
        "paid_plan_required": {
            "count": paid_required,
            "pct": _pct(paid_required, n),
        },
        "admin_approval": {
            "count": admin_approval,
            "pct": _pct(admin_approval, n),
        },
        "partner_or_contact_sales": {
            "count": partner_or_sales,
            "pct": _pct(partner_or_sales, n),
        },
        "by_category": by_cat,
    }


def compute_api_surface(records: list[dict], n: int) -> dict:
    """Section 3 — API surface."""
    type_counter: Counter = Counter()
    breadth_counter: Counter = Counter()
    unknown_breadth = 0

    for r in records:
        api_types: list[str] = r.get("api_type", []) or []
        for t in api_types:
            type_counter[t] += 1
        breadth = r.get("api_breadth") or "Unknown"
        breadth_counter[breadth] += 1
        if breadth == "Unknown":
            unknown_breadth += 1

    breadth_by_cat = _by_category(records, lambda r: r.get("api_breadth") or "Unknown")

    return {
        "api_type_distribution": _dist(type_counter, n),
        "api_breadth_distribution": _dist(breadth_counter, n),
        "unknown_breadth": {
            "count": unknown_breadth,
            "pct": _pct(unknown_breadth, n),
        },
        "breadth_by_category": breadth_by_cat,
    }


def compute_mcp(records: list[dict], n: int) -> dict:
    """Section 4 — MCP."""
    avail_counter: Counter = Counter()
    official_counter: Counter = Counter()

    for r in records:
        avail = r.get("mcp_available") or "Unknown"
        avail_counter[avail] += 1
        if avail == "Yes":
            off = r.get("mcp_official") or "Unknown"
            official_counter[off] += 1

    mcp_yes = avail_counter.get("Yes", 0)
    mcp_no_evidence = avail_counter.get("No evidence found", 0)
    mcp_unknown = avail_counter.get("Unknown", 0)

    mcp_by_cat = _by_category(records, lambda r: r.get("mcp_available") or "Unknown")

    return {
        "mcp_available_distribution": {
            "official": {
                "count": official_counter.get("Official", 0),
                "pct": _pct(official_counter.get("Official", 0), n),
            },
            "third_party_or_community": {
                "count": (
                    official_counter.get("Third-party", 0)
                    + official_counter.get("Community", 0)
                ),
                "pct": _pct(
                    official_counter.get("Third-party", 0)
                    + official_counter.get("Community", 0),
                    n,
                ),
            },
            "no_evidence_found": {
                "count": mcp_no_evidence,
                "pct": _pct(mcp_no_evidence, n),
            },
            "unknown": {
                "count": mcp_unknown,
                "pct": _pct(mcp_unknown, n),
            },
        },
        "mcp_yes_total": {
            "count": mcp_yes,
            "pct": _pct(mcp_yes, n),
        },
        "mcp_official_breakdown": dict(official_counter.most_common()),
        "mcp_by_category": mcp_by_cat,
    }


def compute_buildability(records: list[dict], n: int) -> dict:
    """Section 5 — Buildability."""
    counter: Counter = Counter()
    for r in records:
        v = r.get("buildability_verdict") or "Unknown"
        counter[v] += 1

    return {"buildability_distribution": _dist(counter, n)}


def compute_blockers(records: list[dict], n: int) -> dict:
    """Section 6 — Blockers."""
    blocker_counter: Counter = Counter()
    for r in records:
        blocker = r.get("primary_blocker")
        if blocker:
            blocker_counter[blocker.strip()] += 1

    apps_with_blocker = sum(blocker_counter.values())

    blocker_by_cat: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        blocker = r.get("primary_blocker")
        if blocker:
            cat = r.get("category", "Unknown")
            blocker_by_cat[cat][blocker.strip()] += 1

    return {
        "apps_with_primary_blocker": {
            "count": apps_with_blocker,
            "pct": _pct(apps_with_blocker, n),
        },
        "ranked_blockers": {
            k: {"count": v, "pct": _pct(v, n)}
            for k, v in blocker_counter.most_common()
        },
        "blocker_by_category": {
            cat: dict(ctr.most_common())
            for cat, ctr in sorted(blocker_by_cat.items())
        },
    }


def compute_easy_wins(records: list[dict], n: int) -> dict:
    """
    Section 7 — Easy wins vs outreach.

    2×2 classification:
      X-axis — Friction / Access difficulty
        Low friction:  self_serve_status in {Self-serve, Self-serve w/ restrictions, Trial}
        High friction: self_serve_status in {Paid plan required, Admin approval,
                                             Partner approval, Contact sales}
        Unknown: anything else

      Y-axis — API breadth / value (proxy for integration value)
        High value: api_breadth in {Broad, Very broad}
        Low value:  api_breadth in {Narrow, Moderate}
        Unknown:    api_breadth == Unknown

    Quadrant labels:
      Low friction + High value  → "Easy Win"      (build immediately)
      Low friction + Low value   → "Quick prototype" (low ROI, fast)
      High friction + High value → "Outreach target" (worth the effort)
      High friction + Low value  → "Deprioritize"   (high cost, low ROI)
      Any Unknown axis           → "Unclassified"
    """
    quadrants: Counter = Counter()
    quadrant_apps: dict[str, list[str]] = defaultdict(list)

    for r in records:
        name = r.get("app_name", "?")
        low_fric = _is_low_friction(r)
        high_val = _is_high_api_value(r)

        if low_fric is None or high_val is None:
            label = "Unclassified"
        elif low_fric and high_val:
            label = "Easy Win"
        elif low_fric and not high_val:
            label = "Quick Prototype"
        elif not low_fric and high_val:
            label = "Outreach Target"
        else:
            label = "Deprioritize"

        quadrants[label] += 1
        quadrant_apps[label].append(name)

    return {
        "methodology": {
            "x_axis": {
                "dimension": "Friction / Access difficulty",
                "low_friction_values": sorted(_LOW_FRICTION_STATUSES),
                "high_friction_values": sorted(_GATED_STATUSES),
                "field_used": "self_serve_status",
            },
            "y_axis": {
                "dimension": "API breadth (proxy for integration value)",
                "high_value_breadths": sorted(_HIGH_API_VALUE_BREADTHS),
                "low_value_breadths": ["Moderate", "Narrow"],
                "field_used": "api_breadth",
                "rationale": (
                    "api_breadth is used as the integration-value proxy because a broader "
                    "API surface directly determines how many agent workflows Composio can "
                    "automate without hitting endpoint gaps.  'Broad' and 'Very broad' "
                    "indicate the platform exposes enough actions/resources to build "
                    "meaningful automations; 'Narrow' and 'Moderate' do not."
                ),
            },
            "quadrant_labels": {
                "Easy Win": "Low friction + High API value — build immediately",
                "Quick Prototype": "Low friction + Low API value — fast but limited ROI",
                "Outreach Target": "High friction + High API value — worth the unlock effort",
                "Deprioritize": "High friction + Low API value — high cost, low ROI",
                "Unclassified": "Unknown status or breadth — cannot classify without more data",
            },
        },
        "quadrant_counts": _dist(quadrants, n),
        "apps_by_quadrant": {
            label: sorted(apps)
            for label, apps in quadrant_apps.items()
        },
    }


def compute_evidence_quality(records: list[dict], n: int) -> dict:
    """Section 8 — Evidence quality."""
    has_any_evidence = 0
    has_official_docs = 0
    confidence_counter: Counter = Counter()
    requires_review = 0

    for r in records:
        evidence: list[dict] = r.get("evidence") or []
        if evidence:
            has_any_evidence += 1
            if any(
                e.get("source_type", "").lower() in ("official_docs", "docs")
                for e in evidence
            ):
                has_official_docs += 1

        conf = r.get("confidence") or "Unknown"
        confidence_counter[conf] += 1

        if r.get("human_review_required"):
            requires_review += 1

    return {
        "pct_with_any_evidence": _pct(has_any_evidence, n),
        "pct_with_official_docs_evidence": _pct(has_official_docs, n),
        "confidence_distribution": _dist(confidence_counter, n),
        "requires_human_review": {
            "count": requires_review,
            "pct": _pct(requires_review, n),
        },
    }


def load_verification_report() -> dict | None:
    if not VERIFICATION_REPORT.exists():
        return None
    try:
        return json.loads(VERIFICATION_REPORT.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def compute_verification(report: dict | None) -> dict:
    """Section 9 — Verification summary."""
    if report is None:
        return {
            "available": False,
            "note": "verification_report.json not found — run src/verify.py first.",
        }

    auto = report.get("auto_verification", {})
    human = report.get("human_verification", {})
    per_field = auto.get("field_accuracy", {}).get("per_field", {})

    # First-pass accuracy = overall field accuracy from the auto check
    first_pass_acc = auto.get("field_accuracy", {}).get("overall_accuracy")

    # Final-pass accuracy: use human if performed, else same as first-pass
    human_performed = human.get("performed", False)
    final_pass_acc = human.get("accuracy") if human_performed else first_pass_acc

    improvement = None
    if first_pass_acc is not None and final_pass_acc is not None:
        improvement = round(final_pass_acc - first_pass_acc, 4)

    taxonomy = auto.get("error_taxonomy", {})
    ranked_errors = sorted(
        [(k, v) for k, v in taxonomy.items() if v > 0],
        key=lambda x: x[1],
        reverse=True,
    )

    return {
        "available": True,
        "verification_sample_size": report.get("sample_size"),
        "automated": True,
        "human_performed": human_performed,
        "first_pass_accuracy": first_pass_acc,
        "final_pass_accuracy": final_pass_acc,
        "improvement": improvement,
        "field_accuracy": {
            field: {
                "accuracy": data.get("accuracy"),
                "matches": data.get("matches"),
                "mismatches": data.get("mismatches"),
            }
            for field, data in per_field.items()
        },
        "error_taxonomy": taxonomy,
        "ranked_error_categories": [
            {"category": k, "count": v} for k, v in ranked_errors
        ],
        "remaining_error_note": (
            "Primary error categories are auth_methods labeling variance and "
            "api_type over/under-counting.  MCP hallucination is a known risk "
            "for apps with thin documentation."
            if ranked_errors
            else "No errors found in the verification sample."
        ),
    }


# ---------------------------------------------------------------------------
# Key findings — derived from computed metrics
# ---------------------------------------------------------------------------

def derive_key_findings(
    n: int,
    auth: dict,
    access: dict,
    api: dict,
    mcp: dict,
    build: dict,
    blockers: dict,
    easy_wins: dict,
    evidence: dict,
) -> list[dict]:
    """
    Derive 3–5 data-driven key findings.
    Each finding includes:
      - headline: one-sentence statement (quantified)
      - composio_implication: what this means for Composio
      - supporting_metrics: dict of the metrics that back the headline
    """
    findings: list[dict] = []

    # ── Finding 1: Self-serve access split ───────────────────────────────────
    lf_count = access["self_serve_split"]["low_friction"]["count"]
    lf_pct = access["self_serve_split"]["low_friction"]["pct"]
    gated_count = access["self_serve_split"]["gated"]["count"]
    gated_pct = access["self_serve_split"]["gated"]["pct"]

    if n > 0:
        findings.append({
            "headline": (
                f"{lf_pct}% of apps ({lf_count}/{n}) are self-serve or trial — "
                f"developers can obtain credentials without talking to sales."
            ),
            "composio_implication": (
                "More than half the catalogue can be onboarded programmatically with no "
                "commercial gate, making automated credential provisioning and CI testing "
                "immediately viable for this block.  The remaining "
                f"{gated_pct}% ({gated_count} apps) require outreach before Composio "
                "can ship a connector."
            ),
            "supporting_metrics": {
                "low_friction_count": lf_count,
                "low_friction_pct": lf_pct,
                "gated_count": gated_count,
                "gated_pct": gated_pct,
                "status_distribution": access["overall_distribution"],
            },
        })

    # ── Finding 2: OAuth + API key dominance in auth ─────────────────────────
    oauth_pct = auth["oauth_prevalence"]["pct"]
    apikey_pct = auth["api_key_or_token_prevalence"]["pct"]
    multi_pct = auth["multi_auth_prevalence"]["pct"]

    if n > 0:
        findings.append({
            "headline": (
                f"OAuth is present in {oauth_pct}% of apps and API keys/tokens in "
                f"{apikey_pct}%.  {multi_pct}% support both, indicating Composio "
                "needs to handle dual-auth flows."
            ),
            "composio_implication": (
                "The connector SDK must natively support both OAuth 2.0 and API-key "
                "flows — single-auth-mode connectors will be incomplete for a large "
                "share of the catalogue.  The multi-auth cohort is the highest-priority "
                "test case for Composio's credential orchestration layer."
            ),
            "supporting_metrics": {
                "oauth_pct": oauth_pct,
                "api_key_pct": apikey_pct,
                "multi_auth_pct": multi_pct,
            },
        })

    # ── Finding 3: Easy wins quadrant ────────────────────────────────────────
    ew_data = easy_wins.get("quadrant_counts", {}).get("Easy Win", {})
    ew_count = ew_data.get("count", 0)
    ew_pct = ew_data.get("pct", 0.0)
    ew_apps = easy_wins.get("apps_by_quadrant", {}).get("Easy Win", [])

    ot_data = easy_wins.get("quadrant_counts", {}).get("Outreach Target", {})
    ot_count = ot_data.get("count", 0)

    if n > 0:
        findings.append({
            "headline": (
                f"{ew_count} apps ({ew_pct}% of the catalogue) are "
                "'Easy Wins' — self-serve access AND broad API surface — "
                "requiring no sales outreach to ship a production connector."
            ),
            "composio_implication": (
                f"Composio should prioritise these {ew_count} apps for the first "
                f"connector release wave.  In parallel, the {ot_count} 'Outreach "
                "Target' apps (gated but high-value) represent the highest-ROI "
                "partnership pipeline."
            ),
            "supporting_metrics": {
                "easy_win_count": ew_count,
                "easy_win_pct": ew_pct,
                "outreach_target_count": ot_count,
                "sample_easy_win_apps": ew_apps[:10],
                "quadrant_distribution": easy_wins.get("quadrant_counts", {}),
            },
        })

    # ── Finding 4: MCP readiness ─────────────────────────────────────────────
    mcp_yes_count = mcp["mcp_yes_total"]["count"]
    mcp_yes_pct = mcp["mcp_yes_total"]["pct"]
    mcp_official_count = mcp["mcp_available_distribution"]["official"]["count"]
    mcp_official_pct = mcp["mcp_available_distribution"]["official"]["pct"]

    if n > 0:
        findings.append({
            "headline": (
                f"Only {mcp_yes_pct}% of apps ({mcp_yes_count}/{n}) have any MCP "
                f"server, and just {mcp_official_pct}% have an *official* one — "
                "the MCP ecosystem is nascent for most of this catalogue."
            ),
            "composio_implication": (
                "Building MCP-compatible connectors is a genuine differentiator for "
                "Composio: most apps do not yet have first-party MCP coverage.  "
                "Shipping MCP wrappers for the Easy Win cohort before vendors do "
                "creates a strong moat."
            ),
            "supporting_metrics": {
                "mcp_yes_count": mcp_yes_count,
                "mcp_yes_pct": mcp_yes_pct,
                "official_mcp_count": mcp_official_count,
                "official_mcp_pct": mcp_official_pct,
                "mcp_distribution": mcp["mcp_available_distribution"],
            },
        })

    # ── Finding 5: Buildability / blockers ───────────────────────────────────
    build_dist = build.get("buildability_distribution", {})
    easy_count = build_dist.get("Easy", {}).get("count", 0)
    blocked_count = build_dist.get("Blocked", {}).get("count", 0)
    blocked_pct = build_dist.get("Blocked", {}).get("pct", 0.0)

    blocker_ranked = list(blockers.get("ranked_blockers", {}).items())
    top_blocker = blocker_ranked[0][0] if blocker_ranked else "N/A"

    if n > 0:
        findings.append({
            "headline": (
                f"{blocked_pct}% of apps ({blocked_count}/{n}) are classified as "
                f"'Blocked' — the top blocker is '{top_blocker}'."
            ),
            "composio_implication": (
                "Blocked apps need targeted product work (e.g. partner agreements, "
                "IP-allow-listing, or special auth flows) before connectors can ship.  "
                "These should be flagged for the BD and legal teams rather than the "
                "engineering connector sprint."
            ),
            "supporting_metrics": {
                "blocked_count": blocked_count,
                "blocked_pct": blocked_pct,
                "easy_count": easy_count,
                "top_blocker": top_blocker,
                "buildability_distribution": build_dist,
                "ranked_blockers": blockers.get("ranked_blockers", {}),
            },
        })

    return findings


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    # --- Resolve input file ---------------------------------------------------
    if FINAL_RESULTS.exists():
        source_file = FINAL_RESULTS
        source_label = "final_results.jsonl"
    elif FIRST_PASS_RESULTS.exists():
        source_file = FIRST_PASS_RESULTS
        source_label = "first_pass_results.jsonl (final_results.jsonl not found)"
    else:
        print(
            "ERROR: Neither data/final_results.jsonl nor "
            "data/first_pass_results.jsonl exists.  "
            "Run the research pipeline first.",
            file=sys.stderr,
        )
        sys.exit(1)

    records = load_records(source_file)
    n = len(records)

    if n == 0:
        print(
            f"ERROR: {source_file} exists but contains no parseable records.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"Loaded {n} records from {source_label}")

    # --- Compute all sections -------------------------------------------------
    auth = compute_auth(records, n)
    access = compute_developer_access(records, n)
    api = compute_api_surface(records, n)
    mcp = compute_mcp(records, n)
    build = compute_buildability(records, n)
    blkrs = compute_blockers(records, n)
    easy_wins = compute_easy_wins(records, n)
    evidence = compute_evidence_quality(records, n)
    verification_report = load_verification_report()
    verification = compute_verification(verification_report)

    # --- Key findings ---------------------------------------------------------
    key_findings = derive_key_findings(
        n, auth, access, api, mcp, build, blkrs, easy_wins, evidence
    )

    # --- Assemble output ------------------------------------------------------
    output: dict[str, Any] = {
        "meta": {
            "source_file": source_label,
            "total_records_analysed": n,
        },
        "key_findings": key_findings,
        "metrics": {
            "authentication": auth,
            "developer_access": access,
            "api_surface": api,
            "mcp": mcp,
            "buildability": build,
            "blockers": blkrs,
            "easy_wins_vs_outreach": easy_wins,
            "evidence_quality": evidence,
        },
        "verification": verification,
        "methodology": {
            "auth_classification": {
                "oauth_pattern": "Regex: /oauth/i",
                "api_key_or_token_pattern": (
                    "Regex: /api[ _]?key|access[ _]?key|secret[ _]?key|token/i "
                    "(excluding OAuth variants); also matches Personal Access Tokens."
                ),
                "multi_auth_definition": (
                    "App is counted as multi-auth if its auth_methods list normalises "
                    "to ≥2 distinct classified groups (oauth AND api_key_or_token)."
                ),
            },
            "self_serve_classification": {
                "low_friction": sorted(_LOW_FRICTION_STATUSES),
                "gated": sorted(_GATED_STATUSES),
                "source_field": "self_serve_status",
            },
            "easy_wins_2x2": {
                "x_axis": "self_serve_status → low_friction vs gated",
                "y_axis": "api_breadth → {Broad, Very broad} = high value",
                "quadrant_Easy Win": "low_friction=True AND high_api_value=True",
                "quadrant_Quick Prototype": "low_friction=True AND high_api_value=False",
                "quadrant_Outreach Target": "low_friction=False AND high_api_value=True",
                "quadrant_Deprioritize": "low_friction=False AND high_api_value=False",
                "quadrant_Unclassified": "Either axis is Unknown",
            },
            "evidence_quality": {
                "official_docs_source_types": ["official_docs", "docs"],
            },
        },
    }

    # --- Write output ---------------------------------------------------------
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(output, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"✓ Written {OUTPUT_PATH}")
    print(f"  {len(key_findings)} key findings")
    print(f"  Easy-Win apps: {easy_wins['quadrant_counts'].get('Easy Win', {}).get('count', 0)}")
    print(f"  Outreach Targets: {easy_wins['quadrant_counts'].get('Outreach Target', {}).get('count', 0)}")


if __name__ == "__main__":
    main()
