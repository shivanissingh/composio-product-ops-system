"""
schema.py — Pydantic models for the app research pipeline.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Input schema — one record from data/apps.json
# ---------------------------------------------------------------------------

class AppInput(BaseModel):
    id: int
    name: str
    url_hint: str
    category: str


# ---------------------------------------------------------------------------
# Literal type aliases — all enum fields validated strictly
# ---------------------------------------------------------------------------

SelfServeStatus = Literal[
    "Self-serve",
    "Self-serve w/ restrictions",
    "Trial",
    "Paid plan required",
    "Admin approval",
    "Partner approval",
    "Contact sales",
    "Unknown",
]

ApiType = Literal["REST", "GraphQL", "SDK", "CLI", "None found"]

ApiBreadth = Literal["Narrow", "Moderate", "Broad", "Very broad", "Unknown"]

McpAvailable = Literal["Yes", "No evidence found", "Unknown"]

McpOfficial = Literal["Official", "Third-party", "Community"]

BuildabilityVerdict = Literal["Easy", "Possible", "Difficult", "Blocked", "Unknown"]

Confidence = Literal["High", "Medium", "Low"]


# ---------------------------------------------------------------------------
# Nested models
# ---------------------------------------------------------------------------

class Evidence(BaseModel):
    """A single cited evidence item."""
    claim: str
    url: str
    source_type: str   # e.g. "docs", "blog", "forum", "github", "other"


# ---------------------------------------------------------------------------
# Output schema — one fully-researched app record
# ---------------------------------------------------------------------------

class AppResearch(BaseModel):
    """Fully-researched record for one app."""

    app_name: str
    category: str
    one_line_description: str

    # ---- Auth ---------------------------------------------------------------
    auth_methods: list[str] = Field(
        description="e.g. ['OAuth 2.0', 'API Key']"
    )
    credential_acquisition: str = Field(
        description="Step-by-step description of how a developer actually obtains credentials."
    )

    # ---- Access / pricing ---------------------------------------------------
    self_serve_status: SelfServeStatus
    access_notes: str

    # ---- API ----------------------------------------------------------------
    api_type: list[ApiType]
    api_breadth: ApiBreadth
    api_docs_url: str | None = None

    # ---- MCP ----------------------------------------------------------------
    mcp_available: McpAvailable
    mcp_official: McpOfficial | None = None
    mcp_url: str | None = None

    # ---- Buildability -------------------------------------------------------
    buildability_verdict: BuildabilityVerdict
    primary_blocker: str | None = None

    # ---- Meta ---------------------------------------------------------------
    evidence: list[Evidence] = Field(default_factory=list)
    confidence: Confidence
    confidence_reason: str
    human_review_required: bool
    agent_notes: str | None = None
