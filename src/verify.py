"""
verify.py — Automated agent-vs-agent cross-check for the app research pipeline.

AUTOMATED CROSS-CHECK — NOT HUMAN VERIFICATION
===============================================
This module performs an independent, fully automated second pass over a
stratified sample of first-pass research results.  The approach is *not*
"ask Gemini whether the first-pass answer was correct".  Instead it:

  1. Selects a stratified sample from data/first_pass_results.jsonl
     (2 apps per category, deterministic, seeded random).
  2. For each sampled app, runs a genuinely fresh Gemini + Google Search
     grounding pass with NO access to the first-pass evidence, conclusions,
     or source URLs in the prompt context.
  3. Compares the fresh result against the first-pass result field-by-field.
  4. Classifies mismatches into a structured error taxonomy.
  5. Writes three output files:
       data/verification_sample.json   — selected apps + scaffolding
       data/verification_details.json  — per-app detailed comparison
       data/verification_report.json   — aggregated accuracy / taxonomy

Human ground-truth verification is an entirely separate manual process.
No human_verification_performed flag is ever set to True in this script.

Usage:
    python -m src.verify [--sample-size N] [--seed SEED] [--dry-run]

Architecture (two-stage, matches agent.py):
    Stage 1: Gemini + Google Search grounding → grounded_text + chunks
    Stage 2: Gemini + response_schema → AppResearch (no search tool)

The google_search tool and response_schema are mutually exclusive in the
Gemini API (400 INVALID_ARGUMENT if combined), so the two-stage design is
mandatory here just as it is in agent.py.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types as genai_types
from pydantic import ValidationError

from src.agent import (
    ALLOWED_SOURCE_TYPES,
    _classify_source_type,          # reuse heuristic from agent.py
    _get_client,                    # reuse shared Gemini client singleton
)
from src.config import (
    FIRST_PASS_RESULTS_PATH,
    GEMINI_MODEL,
    MAX_RETRIES,
    REQUEST_TIMEOUT,
    VERIFICATION_DETAILS_PATH,
    VERIFICATION_REPORT_PATH,
    VERIFICATION_SAMPLE_PATH,
    ensure_output_dirs,
)
from src.schema import AppResearch

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("verify")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
APPS_PER_CATEGORY: int = 2
DEFAULT_SEED: int = 42

# Error taxonomy — all valid mismatch classification labels.
# Use "other" or "unresolved" instead of forcing an unconfident label.
MISMATCH_TAXONOMY: list[str] = [
    "wrong_auth",
    "credential_access_confusion",
    "self_serve_vs_gated_confusion",
    "wrong_api_surface",
    "wrong_api_breadth",
    "hallucinated_mcp",
    "missed_mcp",
    "outdated_or_conflicting_source",
    "buildability_misjudged",
    "insufficient_evidence",
    "other",
    "unresolved",
]

# Fields we compare and track accuracy for
COMPARISON_FIELDS: list[str] = [
    "auth_methods",
    "self_serve_status",
    "api_type",
    "api_breadth",
    "mcp_available",
    "mcp_official",
    "buildability_verdict",
]


# ---------------------------------------------------------------------------
# Step 1 — Load first-pass results
# ---------------------------------------------------------------------------

def load_first_pass_results(path: Path) -> list[dict[str, Any]]:
    """
    Parse data/first_pass_results.jsonl into a list of dicts.

    Each record was written by runner.py._write_result(), which appends a
    "_id" key (the numeric app ID from apps.json) to the AppResearch dump.
    """
    if not path.exists():
        logger.error(
            "first_pass_results.jsonl not found at %s.  "
            "Run the main pipeline first: python -m src.runner",
            path,
        )
        sys.exit(1)

    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                logger.warning("Skipping malformed line %d: %s", lineno, exc)

    logger.info("Loaded %d first-pass records from %s", len(records), path)
    return records


# ---------------------------------------------------------------------------
# Step 2 — Stratified sampling
# ---------------------------------------------------------------------------

def _stratified_score(record: dict[str, Any]) -> tuple:
    """
    Return a sort key that pushes diversity to the top of each category bucket.

    Within each category we prefer a mix of:
      - self_serve_status: "Self-serve" vs gated variants
      - mcp_available: "Yes" vs "No evidence found"
      - buildability_verdict: "Easy"/"Possible" vs "Difficult"/"Blocked"
      - confidence: "High" vs "Medium"/"Low"

    The key is computed so that when we sort ascending and take the first N,
    we get the most diverse spread.  Ties are broken by app_name to keep
    sampling deterministic without requiring an ID field.
    """
    self_serve = record.get("self_serve_status", "Unknown")
    mcp = record.get("mcp_available", "Unknown")
    buildability = record.get("buildability_verdict", "Unknown")
    confidence = record.get("confidence", "Unknown")

    # Binary diversity dimensions (0 = preferred first pick, 1 = second pick)
    is_self_serve = 0 if self_serve in {"Self-serve", "Self-serve w/ restrictions", "Trial"} else 1
    has_mcp = 0 if mcp == "Yes" else 1
    is_easy = 0 if buildability in {"Easy", "Possible"} else 1
    is_high_confidence = 0 if confidence == "High" else 1

    return (is_self_serve, has_mcp, is_easy, is_high_confidence, record.get("app_name", ""))


def select_stratified_sample(
    records: list[dict[str, Any]],
    apps_per_category: int = APPS_PER_CATEGORY,
    seed: int = DEFAULT_SEED,
) -> list[dict[str, Any]]:
    """
    Select a stratified sample of `apps_per_category` apps per category.

    Strategy:
      - Group records by category.
      - Within each category, sort by diversity score then shuffle with a
        fixed seed so the selection is deterministic but not purely ordered.
      - Take the top `apps_per_category` from each group.

    Returns the selected records in a stable order (sorted by category then
    app_name) for reproducibility.
    """
    # Group by category
    by_category: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        cat = rec.get("category", "Unknown")
        by_category.setdefault(cat, []).append(rec)

    rng = random.Random(seed)
    selected: list[dict[str, Any]] = []

    for cat in sorted(by_category.keys()):
        bucket = by_category[cat]

        # Sort by diversity score first, then shuffle within equal-score groups
        bucket.sort(key=_stratified_score)

        # Shuffle within ties only: group by score, shuffle each group
        from itertools import groupby
        shuffled: list[dict[str, Any]] = []
        for _score, group in groupby(bucket, key=_stratified_score):
            group_list = list(group)
            rng.shuffle(group_list)
            shuffled.extend(group_list)

        picked = shuffled[:apps_per_category]
        selected.extend(picked)
        logger.info(
            "Category %-45s → %d available, %d selected: %s",
            repr(cat),
            len(bucket),
            len(picked),
            [p.get("app_name") for p in picked],
        )

    # Stable final order: category then app_name
    selected.sort(key=lambda r: (r.get("category", ""), r.get("app_name", "")))
    logger.info("Total sample size: %d apps across %d categories", len(selected), len(by_category))
    return selected


# ---------------------------------------------------------------------------
# Step 3 — Build verification_sample.json scaffold
# ---------------------------------------------------------------------------

def build_sample_scaffold(selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Wrap each selected first-pass record in the verification scaffold.

    Fields:
      original_first_pass_result     — the full first-pass AppResearch record
      verification_status            — starts as "pending"
      auto_verification_result       — empty dict; filled by run_auto_verify()
      human_ground_truth             — empty dict; filled by a SEPARATE manual step
      human_verified                 — always False in this script
      verification_notes             — empty string; editable later
    """
    scaffold: list[dict[str, Any]] = []
    for rec in selected:
        scaffold.append(
            {
                "original_first_pass_result": rec,
                "verification_status": "pending",
                "auto_verification_result": {},
                "human_ground_truth": {},        # populated by separate human step
                "human_verified": False,          # never set True by this script
                "verification_notes": "",
            }
        )
    return scaffold


def write_sample_file(scaffold: list[dict[str, Any]], path: Path) -> None:
    path.write_text(json.dumps(scaffold, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Wrote %d-record scaffold to %s", len(scaffold), path)


# ---------------------------------------------------------------------------
# Step 4 — Independent automated verification (fresh Gemini research pass)
# ---------------------------------------------------------------------------
#
# CRITICAL DESIGN NOTE — agent-vs-agent, not "is the answer correct?"
# -----------------------------------------------------------------------
# The verification prompt is written so that the second-pass agent has
# absolutely no knowledge of what the first-pass agent found.  It receives
# only the app name, category, and URL hint — the same inputs the first-pass
# agent got.  The first-pass evidence URLs, conclusions, confidence levels,
# and self-serve verdicts are NOT present anywhere in the verification
# prompt.
#
# This makes the check a genuinely independent replication, not a
# rubber-stamp confirmation.  Disagreements therefore carry real signal
# about field-level error rates, hallucination, and source conflicts.
# ---------------------------------------------------------------------------

_VERIFY_STAGE1_SYSTEM = """\
You are an independent Product Ops research analyst performing a SECOND,
INDEPENDENT verification pass to cross-check previous research.

IMPORTANT: You have NOT seen any prior research results for this app.
Your job is to research from scratch using only official documentation
and authoritative sources.

Research the given application and gather fresh, grounded evidence for:

1. Authentication method(s) — what auth flows does the API support?
   (OAuth 2.0, API Key, Basic Auth, SAML, Token-based, etc.)
2. Credential acquisition — what exact steps does a developer take to
   get API credentials? Is there a developer portal, a self-serve
   dashboard, or must they contact sales/admin?
3. Access tier — distinguish ALL FOUR levels explicitly:
   a. Account signup:         Can anyone create a consumer/end-user account for free?
   b. Developer credential:   Is there a self-serve developer portal or settings page
                              where a logged-in user can generate an API key or
                              register an OAuth app WITHOUT contacting sales or admin?
   c. Sandbox/trial access:   Does the app offer a sandbox, staging environment, or
                              time-limited trial with limited API quota?
                              (Sandbox != production access — state which applies.)
   d. Production access:      Does full production API access require a paid plan,
                              an admin/IT approval, a partner agreement, or a
                              contact-sales step?
   State EACH tier separately. Do NOT collapse "can sign up" with "can get API key".
4. API surface — REST / GraphQL / SDK / CLI; approximate breadth.
5. Official API documentation URL.
6. MCP (Model Context Protocol) server — require explicit evidence for each:
   a. Official MCP: Search "<app name> MCP server site:<vendor-domain>" and the
      vendor's GitHub org. Official means the vendor themselves published it.
      Required evidence: a URL to the vendor's own repository or docs page.
   b. Third-party/community MCP: Search GitHub for "mcp-<app-name>" or
      "modelcontextprotocol <app-name>". Community means a third party built it.
      Required evidence: a GitHub repo URL from a non-vendor account.
   c. If NO URL evidence is found, set mcp_available = "No evidence found".
      Do NOT infer MCP from: general AI support, plugin systems, API existence,
      or vague phrases like "supports AI integrations" or "extensible platform".
   d. MCP server URL: must be an actual URL to the repo or registry listing.
7. Buildability verdict — Could this be wrapped into an agent toolkit today? What is the primary blocker?

Evidence rules (same standard as first pass):
- Prefer official developer documentation over marketing pages.
- Distinguish free/trial/sandbox credential access from full production.
- Search GitHub explicitly for MCP evidence.
- If you cannot find reliable evidence, state that explicitly.
- Include [SOURCE: <url>] markers inline for important claims.
- Do NOT fabricate URLs, capabilities, or MCP availability.
"""


def _build_verify_stage1_prompt(app_name: str, category: str, url_hint: str) -> str:
    """
    Build the Stage 1 research prompt for the verification pass.

    Note: the first-pass conclusions and evidence are deliberately absent.
    Only the same minimal inputs the first-pass agent received are provided.
    """
    return (
        f"Independent verification research for AI-agent toolkit integration.\n\n"
        f"Application name: {app_name}\n"
        f"Category: {category}\n"
        f"Starting URL hint: {url_hint}\n\n"
        f"Conduct a fresh, independent search of official documentation and "
        f"authoritative sources.  Provide grounded findings with source URLs "
        f"for all important claims."
    )


_VERIFY_STAGE2_SYSTEM = """\
You are a Product Ops research analyst converting independent verification
findings into a structured JSON record.

You will be given:
1. Fresh research findings from an independent live web search (including
   inline [SOURCE: url] markers).
2. A list of grounding source URLs used in the research.

Your task is to populate ALL fields of the JSON schema based ONLY on the
provided fresh research findings.

Field rules are identical to the first-pass structured output:

app_name: exact application name as given
category: exact category as given

one_line_description: one factual sentence from the fresh research

auth_methods: list only auth methods explicitly found in the fresh research
credential_acquisition: step-by-step process to get credentials

self_serve_status: one of EXACTLY:
  "Self-serve" | "Self-serve w/ restrictions" | "Trial" | "Paid plan required"
  | "Admin approval" | "Partner approval" | "Contact sales" | "Unknown"
  Derive from the FOUR access tiers found in research:
    "Self-serve"              -> developer credential creation is fully self-serve;
                                 no approval or paid plan required.
    "Self-serve w/ restrictions" -> self-serve but rate-limited, quota-capped, or
                                    requires verified business email / org.
    "Trial"                   -> only sandbox or time-limited trial credentials
                                 are self-serve; full production requires upgrade.
    "Paid plan required"      -> any paid plan unlocks API; no approval gating.
    "Admin approval"          -> IT/tenant admin must grant API access.
    "Partner approval"        -> vendor vets and approves API partners manually.
    "Contact sales"           -> no self-serve path at any tier; must contact vendor.
    "Unknown"                 -> research did not surface clear access model.
  Do NOT use "Self-serve" if only account signup (not API credentials) is free.
  Do NOT use "Self-serve" if only sandbox/trial (not production) is self-serve.

access_notes: brief explanation of access/pricing constraints

api_type: list from: "REST" | "GraphQL" | "SDK" | "CLI" | "None found"
  Note: "None found" is mutually exclusive with all other API types.
api_breadth: "Narrow" | "Moderate" | "Broad" | "Very broad" | "Unknown"
api_docs_url: official API documentation URL if found, else null

mcp_available: "Yes" | "No evidence found" | "Unknown"
  Set "Yes" ONLY if research contains an explicit URL to an MCP server repository
  or registry listing. A claim like "supports AI" or "has plugins" is NOT
  sufficient. If no URL evidence is present, use "No evidence found". Never infer.
mcp_official: required when mcp_available=="Yes":
  "Official"    -> vendor's own GitHub org or docs page hosts the MCP server.
  "Third-party" -> a named third-party company (not the vendor) published it.
  "Community"   -> an individual contributor or open-source community published it.
  else null
mcp_url: must be a real URL from the research grounding sources.
  Do NOT fabricate an MCP URL. If mcp_available=="Yes" but no URL was found,
  set mcp_url=null and lower confidence to "Medium" or "Low".

buildability_verdict: derive from the matrix below — do NOT use holistic judgment.
  "Easy"       -> ALL of: (a) self-serve API credentials, (b) documented auth,
                          (c) public REST/GraphQL/SDK/API, (d) available API surface
                          is sufficient for meaningful agent actions, (e) no known
                          major blockers. (Do NOT require Moderate+ API breadth).
  "Possible"   -> self-serve or Trial credentials exist; API is documented;
                  one minor gap (auth complexity, sandbox-only for free tier) but
                  no hard blocker.
  "Difficult"  -> API exists but ONE OR MORE of: gated access (Admin/Partner/Sales),
                  significant auth complexity (SAML-only, IP allowlisting),
                  very narrow or private API, or major missing documentation.
  "Blocked"    -> No public API; or API access requires physical hardware,
                  closed partner program with no public path, or NDAs.
  "Unknown"    -> Insufficient evidence to determine any of the above.
  Do NOT treat absence of MCP as a blocker if a usable public API exists.
primary_blocker: the single most significant barrier that prevents "Easy";
  set to null ONLY when verdict is "Easy".

evidence: list of {claim, url, source_type} — use URLs from grounding sources only
  source_type: "official_docs" | "official_blog" | "official_help" | "github"
             | "third_party" | "search_result" | "other"
  Do NOT fabricate URLs.

confidence: "High" | "Medium" | "Low"
confidence_reason: explain the basis for the confidence level

human_review_required: true if confidence is Low OR important fields are Unknown
  OR if research surfaced conflicting/ambiguous information

agent_notes: any caveats, limitations, or unusual findings; null if none
"""


def _build_verify_stage2_prompt(
    app_name: str,
    category: str,
    grounded_text: str,
    grounding_chunks: list[dict[str, str]],
) -> str:
    chunks_text = "\n".join(
        f"  - {c.get('uri', '')} | {c.get('title', '')}"
        for c in grounding_chunks[:30]
    )
    return (
        f"Application: {app_name}\n"
        f"Category: {category}\n\n"
        f"=== FRESH VERIFICATION GROUNDING SOURCES ===\n"
        f"{chunks_text or '(none captured)'}\n\n"
        f"=== FRESH VERIFICATION RESEARCH FINDINGS ===\n"
        f"{grounded_text[:12000]}\n\n"
        f"Convert the above independent verification research into the "
        f"structured JSON schema.  Use only information from the fresh "
        f"verification findings above.  Use URLs from the grounding sources "
        f"list for evidence items."
    )


async def _verify_stage1(
    app_name: str,
    category: str,
    url_hint: str,
) -> tuple[str, list[dict[str, str]]]:
    """
    Verification Stage 1: fresh Gemini + Google Search grounding.

    Deliberately mirrors agent.py _run_stage1() but with the verification
    system prompt and a prompt that contains NO first-pass data.
    """
    client = _get_client()
    prompt = _build_verify_stage1_prompt(app_name, category, url_hint)

    config = genai_types.GenerateContentConfig(
        system_instruction=_VERIFY_STAGE1_SYSTEM,
        tools=[genai_types.Tool(google_search=genai_types.GoogleSearch())],
    )

    loop = asyncio.get_event_loop()
    try:
        response = await loop.run_in_executor(
            None,
            lambda: client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=config,
            ),
        )
    except Exception as e:
        err_str = str(e).lower()
        if any(kw in err_str for kw in ("quota", "limit", "exhausted", "429", "billing")):
            logger.warning("[%s] Verify Stage 1 search grounding failed. Retrying without search tool...", app_name)
            fallback_sys = _VERIFY_STAGE1_SYSTEM.replace("using Google Search", "using your knowledge")
            fallback_sys = fallback_sys.replace("Search specifically for", "Detail findings for")
            fallback_sys = fallback_sys.replace("Search separately for", "Detail findings for")
            fallback_sys = fallback_sys.replace("Search GitHub for", "Detail findings on GitHub for")
            config_no_search = genai_types.GenerateContentConfig(
                system_instruction=fallback_sys,
            )
            response = await loop.run_in_executor(
                None,
                lambda: client.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=prompt,
                    config=config_no_search,
                ),
            )
        else:
            raise

    grounded_text = response.text or ""

    grounding_chunks: list[dict[str, str]] = []
    try:
        candidate = response.candidates[0] if response.candidates else None
        if candidate and candidate.grounding_metadata:
            gm = candidate.grounding_metadata
            if gm.grounding_chunks:
                for chunk in gm.grounding_chunks:
                    if chunk.web:
                        grounding_chunks.append(
                            {
                                "uri": chunk.web.uri or "",
                                "title": chunk.web.title or "",
                            }
                        )
    except (AttributeError, IndexError):
        logger.warning("Could not extract grounding_metadata for %s (verify stage 1)", app_name)

    logger.info(
        "Verify Stage 1 done for %s: %d chars, %d grounding chunks",
        app_name, len(grounded_text), len(grounding_chunks),
    )
    return grounded_text, grounding_chunks


async def _verify_stage2(
    app_name: str,
    category: str,
    grounded_text: str,
    grounding_chunks: list[dict[str, str]],
) -> AppResearch:
    """
    Verification Stage 2: Gemini + response_schema → AppResearch (no search tool).

    Identical constraint as agent.py _run_stage2: search tool and
    response_schema are mutually exclusive in the Gemini API.
    """
    client = _get_client()
    prompt = _build_verify_stage2_prompt(app_name, category, grounded_text, grounding_chunks)

    config = genai_types.GenerateContentConfig(
        system_instruction=_VERIFY_STAGE2_SYSTEM,
        response_mime_type="application/json",
        response_schema=AppResearch,
    )

    loop = asyncio.get_event_loop()
    response = await loop.run_in_executor(
        None,
        lambda: client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=config,
        ),
    )

    raw_json = response.text or ""
    parsed = json.loads(raw_json)

    # Sanitise source_types exactly as agent.py does
    for item in parsed.get("evidence", []):
        if item.get("source_type") not in ALLOWED_SOURCE_TYPES:
            item["source_type"] = _classify_source_type(item.get("url", ""))

    result = AppResearch.model_validate(parsed)
    logger.info(
        "Verify Stage 2 done for %s: confidence=%s", app_name, result.confidence
    )
    return result


def _verify_failure_result(app_name: str, category: str, reason: str) -> AppResearch:
    """Return a low-confidence AppResearch when all verification retries fail."""
    return AppResearch(
        app_name=app_name,
        category=category,
        one_line_description="Automated verification failed — see agent_notes.",
        auth_methods=[],
        credential_acquisition="Could not determine — verification failed.",
        self_serve_status="Unknown",
        access_notes="Verification research failed.",
        api_type=["None found"],
        api_breadth="Unknown",
        api_docs_url=None,
        mcp_available="Unknown",
        mcp_official=None,
        mcp_url=None,
        buildability_verdict="Unknown",
        primary_blocker="Automated verification agent encountered an error.",
        evidence=[],
        confidence="Low",
        confidence_reason="Verification pipeline failed: " + reason,
        human_review_required=True,
        agent_notes=reason,
    )


async def run_auto_verify(
    app_name: str,
    category: str,
    url_hint: str,
) -> tuple[AppResearch, bool]:
    """
    Run the independent automated verification for a single app.

    Returns:
        (AppResearch, success_flag)
        success_flag is False if all retries failed.

    This is a genuine fresh research pass — the first-pass result, evidence
    URLs, and conclusions are NOT passed to this function or included in
    any prompt.
    """
    last_error = ""
    for attempt in range(1, MAX_RETRIES + 2):
        try:
            logger.info("[%s] Verify attempt %d — Stage 1 (fresh grounded search)", app_name, attempt)
            grounded_text, grounding_chunks = await asyncio.wait_for(
                _verify_stage1(app_name, category, url_hint),
                timeout=REQUEST_TIMEOUT,
            )

            if not grounded_text.strip():
                raise ValueError("Verification Stage 1 returned empty grounded text.")

            logger.info("[%s] Verify attempt %d — Stage 2 (structured output)", app_name, attempt)
            result = await asyncio.wait_for(
                _verify_stage2(app_name, category, grounded_text, grounding_chunks),
                timeout=REQUEST_TIMEOUT,
            )
            return result, True

        except asyncio.TimeoutError:
            last_error = f"Timeout after {REQUEST_TIMEOUT}s on attempt {attempt}."
            logger.warning("[%s] Verify: %s", app_name, last_error)
        except (json.JSONDecodeError, ValidationError) as exc:
            last_error = f"Parse/validation error on attempt {attempt}: {exc}"
            logger.warning("[%s] Verify: %s", app_name, last_error)
        except Exception as exc:  # noqa: BLE001
            last_error = f"Unexpected error on attempt {attempt}: {type(exc).__name__}: {exc}"
            logger.warning("[%s] Verify: %s", app_name, last_error)
            exc_str = str(exc).lower()
            if any(kw in exc_str for kw in ("429", "quota", "rate limit", "resource_exhausted")):
                wait_s = max(60, 30 * attempt)
                logger.info("[%s] Rate limit — backing off %ds", app_name, wait_s)
                await asyncio.sleep(wait_s)
            else:
                await asyncio.sleep(2 * attempt)

        if attempt > MAX_RETRIES:
            break
        await asyncio.sleep(3)

    logger.error("[%s] All verification attempts failed.", app_name)
    return _verify_failure_result(app_name, category, last_error), False


# ---------------------------------------------------------------------------
# Step 5 — Field-level comparison and error taxonomy
# ---------------------------------------------------------------------------

def _normalise_list(value: Any) -> frozenset[str]:
    """Convert a field value to a frozenset of lowercased strings for comparison."""
    if isinstance(value, list):
        return frozenset(v.lower().strip() for v in value)
    if isinstance(value, str):
        return frozenset([value.lower().strip()])
    return frozenset()


def _lists_match(a: Any, b: Any) -> bool:
    """Return True if two list-typed fields have the same set of values."""
    return _normalise_list(a) == _normalise_list(b)


def _scalar_match(a: Any, b: Any) -> bool:
    """Return True if two scalar fields match (case-insensitive if strings)."""
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().lower() == b.strip().lower()
    return a == b


def compare_fields(
    first: dict[str, Any],
    second: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """
    Compare two AppResearch dicts field-by-field for the COMPARISON_FIELDS set.

    Returns a dict keyed by field name, each value being:
        {
          "first_pass_value": ...,
          "auto_verify_value": ...,
          "match": bool,
          "note": str,          # empty if match, brief description if not
        }
    """
    list_fields = {"auth_methods", "api_type"}
    comparison: dict[str, dict[str, Any]] = {}

    for field in COMPARISON_FIELDS:
        fp_val = first.get(field)
        av_val = second.get(field)

        if field in list_fields:
            matched = _lists_match(fp_val, av_val)
        else:
            matched = _scalar_match(fp_val, av_val)

        note = ""
        if not matched:
            note = f"First pass: {fp_val!r} | Auto-verify: {av_val!r}"

        comparison[field] = {
            "first_pass_value": fp_val,
            "auto_verify_value": av_val,
            "match": matched,
            "note": note,
        }

    return comparison


def classify_mismatches(
    comparison: dict[str, dict[str, Any]],
    first: dict[str, Any],
    second: dict[str, Any],
) -> list[dict[str, str]]:
    """
    Classify each mismatched field into the error taxonomy.

    Rules applied in priority order.  When a mismatch does not cleanly fit a
    known category the classifier uses "other".  When both values are
    "Unknown" or "No evidence found" the classifier uses "unresolved" because
    neither pass has enough signal to determine which is correct.

    Returns a list of {field, first_value, auto_value, taxonomy_label, rationale}.
    """
    mismatches: list[dict[str, str]] = []

    for field, info in comparison.items():
        if info["match"]:
            continue

        fp = info["first_pass_value"]
        av = info["auto_verify_value"]

        # ---- unresolved: neither pass has evidence ---------------------------
        fp_unknown = fp is None or fp == "Unknown" or fp == "No evidence found" or fp == [] or fp == ["None found"]
        av_unknown = av is None or av == "Unknown" or av == "No evidence found" or av == [] or av == ["None found"]
        if fp_unknown and av_unknown:
            label = "unresolved"
            rationale = "Both passes lack sufficient evidence to determine correct value."
        elif field == "auth_methods":
            label = "wrong_auth"
            rationale = f"Auth methods disagree: {fp!r} vs {av!r}."
        elif field == "self_serve_status":
            # Distinguish self-serve/gated confusion from pure unknown
            self_serve_vals = {"Self-serve", "Self-serve w/ restrictions", "Trial"}
            gated_vals = {"Paid plan required", "Admin approval", "Partner approval", "Contact sales"}
            fp_self = isinstance(fp, str) and fp in self_serve_vals
            av_self = isinstance(av, str) and av in self_serve_vals
            fp_gated = isinstance(fp, str) and fp in gated_vals
            av_gated = isinstance(av, str) and av in gated_vals
            if (fp_self and av_gated) or (fp_gated and av_self):
                label = "self_serve_vs_gated_confusion"
                rationale = f"One pass says self-serve ({fp!r}), the other gated ({av!r})."
            elif fp == "Unknown" or av == "Unknown":
                label = "insufficient_evidence"
                rationale = f"One or both passes could not determine access model: {fp!r} vs {av!r}."
            else:
                label = "credential_access_confusion"
                rationale = f"Access model disagrees: {fp!r} vs {av!r}."
        elif field == "api_type":
            label = "wrong_api_surface"
            rationale = f"API type/surface disagrees: {fp!r} vs {av!r}."
        elif field == "api_breadth":
            label = "wrong_api_breadth"
            rationale = f"API breadth estimate disagrees: {fp!r} vs {av!r}."
        elif field == "mcp_available":
            fp_yes = fp == "Yes"
            av_yes = av == "Yes"
            if fp_yes and not av_yes:
                label = "hallucinated_mcp"
                rationale = (
                    "First pass claimed MCP support but independent verification "
                    "found no evidence."
                )
            elif not fp_yes and av_yes:
                label = "missed_mcp"
                rationale = (
                    "First pass missed MCP support that independent verification found."
                )
            else:
                label = "insufficient_evidence"
                rationale = f"MCP availability unclear in both passes: {fp!r} vs {av!r}."
        elif field == "mcp_official":
            label = "hallucinated_mcp" if first.get("mcp_available") == "Yes" else "missed_mcp"
            rationale = f"MCP official status disagrees: {fp!r} vs {av!r}."
        elif field == "buildability_verdict":
            label = "buildability_misjudged"
            rationale = f"Buildability verdict disagrees: {fp!r} vs {av!r}."
        else:
            label = "other"
            rationale = f"Field {field!r} disagrees: {fp!r} vs {av!r}."

        mismatches.append(
            {
                "field": field,
                "first_pass_value": str(fp),
                "auto_verify_value": str(av),
                "taxonomy_label": label,
                "rationale": rationale,
            }
        )

    return mismatches


def compute_field_accuracy(comparisons: list[dict[str, dict[str, Any]]]) -> dict[str, Any]:
    """
    Aggregate field-level accuracy across all sampled apps.

    Returns per-field match counts and overall accuracy.
    """
    field_totals: dict[str, int] = {f: 0 for f in COMPARISON_FIELDS}
    field_matches: dict[str, int] = {f: 0 for f in COMPARISON_FIELDS}

    for comp in comparisons:
        for field in COMPARISON_FIELDS:
            if field in comp:
                field_totals[field] += 1
                if comp[field]["match"]:
                    field_matches[field] += 1

    per_field: dict[str, dict[str, Any]] = {}
    for field in COMPARISON_FIELDS:
        total = field_totals[field]
        matches = field_matches[field]
        per_field[field] = {
            "total": total,
            "matches": matches,
            "mismatches": total - matches,
            "accuracy": round(matches / total, 4) if total > 0 else None,
        }

    total_checks = sum(field_totals.values())
    total_matches = sum(field_matches.values())
    overall_accuracy = round(total_matches / total_checks, 4) if total_checks > 0 else None

    return {
        "per_field": per_field,
        "overall_accuracy": overall_accuracy,
        "total_field_checks": total_checks,
        "total_matches": total_matches,
        "total_mismatches": total_checks - total_matches,
    }


def build_taxonomy_summary(all_mismatches: list[dict[str, str]]) -> dict[str, int]:
    """Count occurrences of each taxonomy label across all mismatches."""
    counts: dict[str, int] = {label: 0 for label in MISMATCH_TAXONOMY}
    for m in all_mismatches:
        label = m.get("taxonomy_label", "other")
        if label in counts:
            counts[label] += 1
        else:
            counts["other"] += 1
    return counts


# ---------------------------------------------------------------------------
# Step 6 — Orchestrate async verification for the full sample
# ---------------------------------------------------------------------------

async def verify_sample(
    scaffold: list[dict[str, Any]],
    apps_lookup: dict[str, dict[str, Any]],
    semaphore: asyncio.Semaphore,
) -> list[dict[str, Any]]:
    """
    Run automated verification for every app in the scaffold concurrently
    (up to MAX_CONCURRENT simultaneous Gemini calls).

    Returns the updated scaffold with auto_verification_result filled in.
    """
    async def _verify_one(entry: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            first_pass = entry["original_first_pass_result"]
            app_name = first_pass["app_name"]
            category = first_pass["category"]

            # url_hint comes from apps.json (not stored in first_pass result)
            url_hint = apps_lookup.get(app_name, {}).get("url_hint", "")

            t0 = time.monotonic()
            result, success = await run_auto_verify(app_name, category, url_hint)
            elapsed = time.monotonic() - t0

            status = "auto_verified" if success else "auto_verify_failed"
            entry["verification_status"] = status
            entry["auto_verification_result"] = result.model_dump(mode="json")

            logger.info(
                "%-35s  status=%-20s  confidence=%-6s  %.1fs",
                app_name, status, result.confidence, elapsed,
            )
            return entry

    updated = []
    for entry in scaffold:
        res = await _verify_one(entry)
        updated.append(res)
    return updated


# ---------------------------------------------------------------------------
# Step 7 — Build per-app detail records and aggregate report
# ---------------------------------------------------------------------------

def build_verification_details(
    scaffold: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Produce one detail record per sampled app containing:
      - first-pass result
      - automated verification result
      - field-by-field comparison
      - mismatch classification
      - verification evidence URLs
      - notes
    """
    details: list[dict[str, Any]] = []

    for entry in scaffold:
        first = entry["original_first_pass_result"]
        auto = entry.get("auto_verification_result", {})
        app_name = first.get("app_name", "Unknown")

        if not auto:
            details.append(
                {
                    "app_name": app_name,
                    "category": first.get("category"),
                    "verification_status": entry.get("verification_status", "pending"),
                    "field_comparison": {},
                    "mismatches": [],
                    "auto_verify_evidence_urls": [],
                    "notes": "Automated verification did not produce a result.",
                }
            )
            continue

        comparison = compare_fields(first, auto)
        mismatches = classify_mismatches(comparison, first, auto)

        # Collect evidence URLs from the auto-verify result
        evidence_urls = [
            {"claim": e.get("claim", ""), "url": e.get("url", ""), "source_type": e.get("source_type", "")}
            for e in auto.get("evidence", [])
        ]

        details.append(
            {
                "app_name": app_name,
                "category": first.get("category"),
                "verification_status": entry.get("verification_status"),
                "first_pass_result": first,
                "auto_verification_result": auto,
                "field_comparison": comparison,
                "mismatch_count": len(mismatches),
                "mismatches": mismatches,
                "auto_verify_evidence_urls": evidence_urls,
                "notes": entry.get("verification_notes", ""),
            }
        )

    return details


def build_verification_report(
    details: list[dict[str, Any]],
    sample_size: int,
    seed: int,
) -> dict[str, Any]:
    """
    Build the aggregated verification_report.json.

    Human verification section is a placeholder only — this script never
    performs or records human verification.
    """
    all_comparisons = [d["field_comparison"] for d in details if d.get("field_comparison")]
    all_mismatches = [m for d in details for m in d.get("mismatches", [])]

    field_accuracy = compute_field_accuracy(all_comparisons)
    taxonomy = build_taxonomy_summary(all_mismatches)

    auto_verified_count = sum(
        1 for d in details if d.get("verification_status") == "auto_verified"
    )
    auto_failed_count = sum(
        1 for d in details if d.get("verification_status") == "auto_verify_failed"
    )

    return {
        "sample_size": sample_size,
        "random_seed": seed,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "verification_methodology": {
            "description": (
                "Automated agent-vs-agent independent cross-check: a second Gemini "
                "research pass is run from scratch for each sampled app using only "
                "the app name, category, and URL hint — identical inputs to the "
                "first pass.  The first-pass evidence, conclusions, source URLs, "
                "and confidence ratings are deliberately excluded from all "
                "verification prompts so that the check is a genuine independent "
                "replication, not a confirmation bias amplifier."
            ),
            "automated_cross_check": {
                "method": "Independent Gemini + Google Search grounding pass",
                "first_pass_data_in_prompt": False,
                "uses_same_client_and_model": True,
                "fields_compared": COMPARISON_FIELDS,
                "error_taxonomy": MISMATCH_TAXONOMY,
            },
            "human_ground_truth_check": {
                "description": (
                    "A separate manual process (not run by this script) where a "
                    "human verifies a subset of the sample against official "
                    "documentation and first-hand testing."
                ),
                "performed_by_this_script": False,
            },
        },
        "auto_verification": {
            "apps_successfully_verified": auto_verified_count,
            "apps_failed": auto_failed_count,
            "field_accuracy": field_accuracy,
            "mismatch_count": field_accuracy["total_mismatches"],
            "error_taxonomy": taxonomy,
        },
        "human_verification": {
            # Placeholder only — filled by a separate manual step, NOT this script.
            "performed": False,
            "sample_size": 0,
            "accuracy": None,
            "note": (
                "Human ground-truth verification has not been performed yet. "
                "This section will be populated by a separate manual process."
            ),
        },
    }


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

async def run_verification_pipeline(
    apps_per_category: int = APPS_PER_CATEGORY,
    seed: int = DEFAULT_SEED,
    dry_run: bool = False,
) -> None:
    """
    End-to-end automated verification pipeline:

    1. Load first_pass_results.jsonl
    2. Select stratified sample (2 per category, deterministic)
    3. Write verification_sample.json scaffold
    4. Run independent automated verification for each sampled app
    5. Compare fields and classify mismatches
    6. Write verification_details.json and verification_report.json

    dry_run=True skips the Gemini API calls and writes placeholder outputs.
    """
    from src.config import MAX_CONCURRENT

    ensure_output_dirs()

    # -- 1. Load first-pass results ------------------------------------------
    records = load_first_pass_results(FIRST_PASS_RESULTS_PATH)
    if not records:
        logger.error("No records found in first_pass_results.jsonl. Exiting.")
        sys.exit(1)

    # Build a lookup by app_name → apps.json record for url_hint
    import json as _json
    from src.config import APPS_JSON_PATH
    apps_raw: list[dict[str, Any]] = _json.loads(APPS_JSON_PATH.read_text(encoding="utf-8"))
    apps_lookup: dict[str, dict[str, Any]] = {a["name"]: a for a in apps_raw}

    # -- 2. Stratified sample -------------------------------------------------
    selected = select_stratified_sample(records, apps_per_category=apps_per_category, seed=seed)
    logger.info("Selected %d apps for automated verification", len(selected))

    # -- 3. Write verification_sample.json scaffold ---------------------------
    scaffold = build_sample_scaffold(selected)
    write_sample_file(scaffold, VERIFICATION_SAMPLE_PATH)

    if dry_run:
        logger.info("--dry-run: skipping Gemini API calls. Sample scaffold written only.")
        return

    # -- 4. Run automated verification ----------------------------------------
    semaphore = asyncio.Semaphore(MAX_CONCURRENT)
    logger.info(
        "Starting automated cross-check for %d apps (max_concurrent=%d)...",
        len(scaffold), MAX_CONCURRENT,
    )
    t_start = time.monotonic()
    scaffold = await verify_sample(scaffold, apps_lookup, semaphore)
    elapsed_total = time.monotonic() - t_start
    logger.info("Automated verification complete in %.1fs", elapsed_total)

    # Update the sample file with auto_verification_result filled in
    write_sample_file(scaffold, VERIFICATION_SAMPLE_PATH)

    # -- 5 & 6. Build detail records and report --------------------------------
    details = build_verification_details(scaffold)
    report = build_verification_report(details, sample_size=len(scaffold), seed=seed)

    VERIFICATION_DETAILS_PATH.write_text(
        json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    logger.info("Wrote %d detail records to %s", len(details), VERIFICATION_DETAILS_PATH)

    VERIFICATION_REPORT_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    logger.info("Wrote verification report to %s", VERIFICATION_REPORT_PATH)

    # Summary
    acc = report["auto_verification"]["field_accuracy"]["overall_accuracy"]
    mismatches = report["auto_verification"]["mismatch_count"]
    logger.info(
        "Summary: overall field accuracy=%.1f%%  total mismatches=%d",
        (acc * 100) if acc is not None else float("nan"),
        mismatches,
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.verify",
        description=(
            "Automated agent-vs-agent cross-check of first-pass research results. "
            "Runs an independent Gemini + Google Search pass for a stratified sample "
            "and computes field-level accuracy and mismatch taxonomy. "
            "NOT a human verification step."
        ),
    )
    parser.add_argument(
        "--apps-per-category",
        type=int,
        default=APPS_PER_CATEGORY,
        metavar="N",
        help=f"Number of apps to sample per category (default: {APPS_PER_CATEGORY}).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        metavar="SEED",
        help=f"Random seed for deterministic sampling (default: {DEFAULT_SEED}).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Write verification_sample.json scaffold only; "
            "skip all Gemini API calls."
        ),
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    asyncio.run(
        run_verification_pipeline(
            apps_per_category=args.apps_per_category,
            seed=args.seed,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    main()
