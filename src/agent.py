"""
agent.py — Gemini research agent for the app integration research pipeline.

Architecture — mandatory two-stage approach:
  Stage 1: Gemini + Google Search grounding
            - Performs live web research with grounding
            - Collects grounded text findings
            - Captures source URLs / citations from grounding_metadata

  Stage 2: Gemini + structured output (response_schema → AppResearch)
            - Converts grounded findings to the AppResearch Pydantic schema
            - Preserves evidence URLs sourced from Stage 1 grounding chunks
            - No search tool in this call (incompatible with response_schema)

Background on the constraint:
  The Gemini API raises 400 INVALID_ARGUMENT if both google_search tool and
  response_schema / response_mime_type are present in the same request.
  The two-stage design is therefore not merely preferred but required.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

from google import genai
from google.genai import types as genai_types
from pydantic import ValidationError

from src.config import GEMINI_API_KEY, GEMINI_MODEL, MAX_RETRIES, REQUEST_TIMEOUT
from src.schema import AppResearch, Evidence

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Gemini client — one shared instance (thread/async safe for reads)
# ---------------------------------------------------------------------------
_client: genai.Client | None = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client


# ---------------------------------------------------------------------------
# Allowed source_type values (defined here to avoid duplication)
# ---------------------------------------------------------------------------
ALLOWED_SOURCE_TYPES = frozenset(
    {
        "official_docs",
        "official_blog",
        "official_help",
        "github",
        "third_party",
        "search_result",
        "other",
    }
)


# ---------------------------------------------------------------------------
# Source-type heuristic classifier
# ---------------------------------------------------------------------------

def _classify_source_type(url: str) -> str:
    """
    Classify a URL into one of the allowed source_type values.
    Heuristic — not a guarantee, but avoids fabrication.
    """
    u = url.lower()
    if "github.com" in u:
        return "github"
    if any(s in u for s in ["docs.", "/docs", "/developer", "/api/", "/reference", "developer."]):
        return "official_docs"
    if any(s in u for s in ["/blog", "blog."]):
        return "official_blog"
    if any(s in u for s in ["help.", "/help", "support.", "/support"]):
        return "official_help"
    return "search_result"


# ---------------------------------------------------------------------------
# Stage 1 — grounded research
# ---------------------------------------------------------------------------

_STAGE1_SYSTEM = """\
You are a Product Ops research analyst evaluating whether an application
can realistically become an AI-agent toolkit for Composio.

Research the given application thoroughly using Google Search.
Gather factual, grounded information about:

1. What the application does (one concise sentence).
2. Authentication method(s): OAuth 2.0, API Key, Basic Auth, Token, SAML, etc.
3. How a developer actually obtains credentials step-by-step.
4. Access tier — distinguish ALL FOUR levels explicitly:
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
5. API surface:
   - REST, GraphQL, SDK, CLI availability.
   - Approximate breadth: Narrow (few endpoints) | Moderate | Broad | Very broad.
   - Official API documentation URL.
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
7. Buildability verdict:
   - Could this be wrapped into an agent toolkit today?
   - What is the primary blocker if any?

Evidence rules:
- Prefer official developer documentation over marketing pages.
- Prefer official documentation over blogs/forums when both exist.
- Search specifically for auth documentation and credential creation.
- Search separately for MCP support. Do not assume MCP from API existence.
- Search GitHub for MCP evidence when relevant.
- Distinguish sandbox/trial access from full production access.
- If you cannot find reliable evidence for a claim, say so explicitly.

Format your response as structured plain text with clear labeled sections.
Include the source URLs that supported your findings inline with each section,
formatted as [SOURCE: <url>] markers.

Do NOT fabricate URLs, API capabilities, auth methods, or MCP availability.
If information is unavailable or ambiguous, state that explicitly.
"""


def _build_stage1_prompt(app: dict[str, Any]) -> str:
    return (
        f"Research the following application for AI-agent toolkit integration:\n\n"
        f"Application name: {app['name']}\n"
        f"Category: {app['category']}\n"
        f"Starting URL hint: {app['url_hint']}\n\n"
        f"Conduct thorough research and provide grounded findings with source URLs "
        f"for all important claims."
    )


async def _run_stage1(app: dict[str, Any]) -> tuple[str, list[dict[str, str]]]:
    """
    Stage 1: Gemini + Google Search grounding.

    Returns:
        (grounded_text, grounding_chunks)
        where grounding_chunks is a list of {"uri": ..., "title": ...}
    """
    client = _get_client()
    prompt = _build_stage1_prompt(app)

    config = genai_types.GenerateContentConfig(
        system_instruction=_STAGE1_SYSTEM,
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
            logger.warning("[%s] Search grounding tool failed with quota/billing error. Retrying Stage 1 without search tool...", app["name"])
            fallback_sys = _STAGE1_SYSTEM.replace("using Google Search", "using your knowledge")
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

    # Extract grounding chunks (source URLs) from grounding_metadata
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
        logger.warning("Could not extract grounding_metadata for %s", app["name"])

    logger.info(
        "Stage 1 done for %s: %d chars, %d grounding chunks",
        app["name"],
        len(grounded_text),
        len(grounding_chunks),
    )
    return grounded_text, grounding_chunks


# ---------------------------------------------------------------------------
# Stage 2 — structured output
# ---------------------------------------------------------------------------

_STAGE2_SYSTEM = """\
You are a Product Ops research analyst converting grounded research findings
into a structured JSON record.

You will be given:
1. Research findings from a live web search (including inline [SOURCE: url] markers).
2. A list of grounding source URLs that were used in the research.

Your task is to populate ALL fields of the JSON schema based ONLY on the
provided research findings. Do not add information from your own training data
that is not present in the findings.

Field-by-field rules:

app_name: exact application name as given
category: exact category as given

one_line_description: one factual sentence from the research

auth_methods: list only auth methods explicitly found in the research
  (e.g. ["OAuth 2.0", "API Key"])
credential_acquisition: step-by-step process a developer follows to get
  credentials, based on research findings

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

api_type: list of EXACTLY the found API types from:
  "REST" | "GraphQL" | "SDK" | "CLI" | "None found"
  Note: "None found" is mutually exclusive with all other API types.
api_breadth: one of: "Narrow" | "Moderate" | "Broad" | "Very broad" | "Unknown"
api_docs_url: the official API documentation URL if found, else null

mcp_available: one of: "Yes" | "No evidence found" | "Unknown"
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

evidence: list of evidence items supporting important claims.
  Each item: {"claim": "...", "url": "...", "source_type": "..."}
  source_type must be one of:
  "official_docs" | "official_blog" | "official_help" | "github"
  | "third_party" | "search_result" | "other"
  Use URLs from the grounding sources list. Do NOT fabricate URLs.
  Prefer direct source URLs over redirect URLs.

confidence: one of: "High" | "Medium" | "Low"
  High: important claims directly supported by authoritative documentation
  Medium: reasonable evidence but some interpretation or gaps
  Low: missing information, ambiguous, conflicting, or weak evidence

confidence_reason: explain the basis for the confidence level

human_review_required: true if confidence is Low OR important fields are Unknown
  OR if the research surfaced conflicting/ambiguous information

agent_notes: any important caveats, limitations, or unusual findings; null if none
"""


def _build_stage2_prompt(
    app: dict[str, Any],
    grounded_text: str,
    grounding_chunks: list[dict[str, str]],
) -> str:
    chunks_text = "\n".join(
        f"  - {c.get('uri', '')} | {c.get('title', '')}"
        for c in grounding_chunks[:30]  # cap to avoid token overflow
    )
    return (
        f"Application: {app['name']}\n"
        f"Category: {app['category']}\n\n"
        f"=== GROUNDING SOURCES ===\n"
        f"{chunks_text or '(none captured)'}\n\n"
        f"=== RESEARCH FINDINGS ===\n"
        f"{grounded_text[:12000]}\n\n"  # cap to avoid token overflow
        f"Convert the above research into the structured JSON schema. "
        f"Use only information present in the research findings. "
        f"Use URLs from the grounding sources list for evidence items."
    )


async def _run_stage2(
    app: dict[str, Any],
    grounded_text: str,
    grounding_chunks: list[dict[str, str]],
) -> AppResearch:
    """
    Stage 2: Gemini with response_schema → AppResearch (NO google_search tool).

    The google_search tool and response_schema are mutually exclusive in the
    Gemini API (causes 400 INVALID_ARGUMENT if combined).
    """
    client = _get_client()
    prompt = _build_stage2_prompt(app, grounded_text, grounding_chunks)

    config = genai_types.GenerateContentConfig(
        system_instruction=_STAGE2_SYSTEM,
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

    # Parse the JSON and validate against the Pydantic model
    parsed = json.loads(raw_json)

    # Sanitise source_types in evidence list to allowed values only
    for item in parsed.get("evidence", []):
        if item.get("source_type") not in ALLOWED_SOURCE_TYPES:
            # Re-classify from the URL if possible
            item["source_type"] = _classify_source_type(item.get("url", ""))

    result = AppResearch.model_validate(parsed)
    logger.info("Stage 2 done for %s: confidence=%s", app["name"], result.confidence)
    return result


# ---------------------------------------------------------------------------
# Failure fallback
# ---------------------------------------------------------------------------

def _failure_result(app: dict[str, Any], reason: str) -> AppResearch:
    """Return a valid low-confidence AppResearch record when all retries fail."""
    return AppResearch(
        app_name=app["name"],
        category=app["category"],
        one_line_description="Research failed — see agent_notes.",
        auth_methods=[],
        credential_acquisition="Could not determine — research failed.",
        self_serve_status="Unknown",
        access_notes="Research failed.",
        api_type=["None found"],
        api_breadth="Unknown",
        api_docs_url=None,
        mcp_available="Unknown",
        mcp_official=None,
        mcp_url=None,
        buildability_verdict="Unknown",
        primary_blocker="Research agent encountered an error.",
        evidence=[],
        confidence="Low",
        confidence_reason="Research pipeline failed: " + reason,
        human_review_required=True,
        agent_notes=reason,
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

async def research_app(app: dict[str, Any]) -> AppResearch:
    """
    Research a single application and return a validated AppResearch record.

    Two-stage pipeline:
      1. Gemini + Google Search grounding → grounded_text + grounding_chunks
      2. Gemini + response_schema (no search tool) → AppResearch

    Retries each stage up to MAX_RETRIES times on recoverable errors.
    Never raises — returns a low-confidence failure record instead.
    """
    app_name = app.get("name", "Unknown")
    last_error = ""

    for attempt in range(1, MAX_RETRIES + 2):  # +1 so first pass + MAX_RETRIES retries
        try:
            logger.info("[%s] Attempt %d — Stage 1 (grounded search)", app_name, attempt)
            grounded_text, grounding_chunks = await asyncio.wait_for(
                _run_stage1(app), timeout=REQUEST_TIMEOUT
            )

            if not grounded_text.strip():
                raise ValueError("Stage 1 returned empty grounded text.")

            logger.info("[%s] Attempt %d — Stage 2 (structured output)", app_name, attempt)
            result = await asyncio.wait_for(
                _run_stage2(app, grounded_text, grounding_chunks),
                timeout=REQUEST_TIMEOUT,
            )
            return result

        except asyncio.TimeoutError:
            last_error = f"Timeout after {REQUEST_TIMEOUT}s on attempt {attempt}."
            logger.warning("[%s] %s", app_name, last_error)
        except (json.JSONDecodeError, ValidationError) as exc:
            last_error = f"Structured output parse/validation error on attempt {attempt}: {exc}"
            logger.warning("[%s] %s", app_name, last_error)
        except Exception as exc:  # noqa: BLE001
            last_error = f"Unexpected error on attempt {attempt}: {type(exc).__name__}: {exc}"
            logger.warning("[%s] %s", app_name, last_error)
            # Rate-limit back-off: wait at least 60s (one full Google free-tier quota
            # window) on 429 / RESOURCE_EXHAUSTED, growing by 30s each retry.
            exc_str = str(exc).lower()
            if any(kw in exc_str for kw in ("429", "quota", "rate limit", "resource_exhausted")):
                wait_s = max(60, 30 * attempt)
                logger.info("[%s] Rate limit detected — backing off %ds", app_name, wait_s)
                await asyncio.sleep(wait_s)
            else:
                await asyncio.sleep(2 * attempt)  # brief back-off for other errors

        if attempt > MAX_RETRIES:
            break
        logger.info("[%s] Retrying (%d/%d)...", app_name, attempt, MAX_RETRIES)
        await asyncio.sleep(3)  # brief pause between retries

    logger.error("[%s] All attempts failed. Returning low-confidence result.", app_name)
    return _failure_result(app, last_error)
