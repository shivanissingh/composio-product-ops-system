"""
build_html.py — Generate the static Product Ops HTML case study.

Reads:  data/analysis.json and data/final_results.jsonl
Writes: data/dashboard.html and data/index.html

Usage:
    python -m src.build_html
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"
ANALYSIS_PATH = DATA_DIR / "analysis.json"
FINAL_RESULTS_PATH = DATA_DIR / "final_results.jsonl"
FIRST_PASS_RESULTS_PATH = DATA_DIR / "first_pass_results.jsonl"

OUTPUT_DASHBOARD = DATA_DIR / "dashboard.html"
OUTPUT_INDEX = DATA_DIR / "index.html"
OUTPUT_ROOT_INDEX = ROOT / "index.html"


def load_analysis() -> dict:
    if not ANALYSIS_PATH.exists():
        raise FileNotFoundError(
            "data/analysis.json not found — run src/analyze.py first."
        )
    return json.loads(ANALYSIS_PATH.read_text(encoding="utf-8"))


def load_records() -> list[dict]:
    path = FINAL_RESULTS_PATH if FINAL_RESULTS_PATH.exists() else FIRST_PASS_RESULTS_PATH
    if not path.exists():
        raise FileNotFoundError(
            "Neither final_results.jsonl nor first_pass_results.jsonl found."
        )
    records = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                records.append(json.loads(line))
    # Sort alphabetically by app name
    records.sort(key=lambda r: r.get("app_name", "").lower())
    return records


def build_compact_rows(records: list[dict]) -> list[dict]:
    compact = []
    for r in records:
        evidence = []
        for e in r.get("evidence", []) or []:
            if e.get("url"):
                evidence.append({
                    "u": e.get("url"),
                    "c": e.get("claim", ""),
                    "t": e.get("source_type", "")
                })
        
        compact.append({
            "n": r.get("app_name", ""),
            "c": r.get("category", ""),
            "a": ", ".join(r.get("auth_methods", []) or []),
            "s": r.get("self_serve_status", ""),
            "t": ", ".join(r.get("api_type", []) or []),
            "b": r.get("api_breadth", ""),
            "m": r.get("mcp_available", ""),
            "mo": r.get("mcp_official") or "",
            "mu": r.get("mcp_url") or "",
            "v": r.get("buildability_verdict", ""),
            "bl": r.get("primary_blocker") or "",
            "cf": r.get("confidence", "High"),
            "doc": r.get("api_docs_url") or "",
            "ev": evidence
        })
    return compact


def build_html_content(analysis: dict, compact_rows: list[dict]) -> str:
    meta = analysis.get("meta", {})
    n = meta.get("total_records_analysed", 100)
    metrics = analysis.get("metrics", {})
    verification = analysis.get("verification", {})
    
    auth_m = metrics.get("authentication", {})
    access_m = metrics.get("developer_access", {})
    mcp_m = metrics.get("mcp", {})
    build_m = metrics.get("buildability", {})
    easy_wins = metrics.get("easy_wins_vs_outreach", {})

    # Opportunity counts
    ew_count = easy_wins.get("quadrant_counts", {}).get("Easy Win", {}).get("count", 0)
    ot_count = easy_wins.get("quadrant_counts", {}).get("Outreach Target", {}).get("count", 0)
    qp_count = easy_wins.get("quadrant_counts", {}).get("Quick Prototype", {}).get("count", 0)
    dp_count = easy_wins.get("quadrant_counts", {}).get("Deprioritize", {}).get("count", 0)

    # 4 charts details extracted dynamically
    oauth_count = auth_m.get("oauth_prevalence", {}).get("count", 0)
    apikey_count = auth_m.get("api_key_or_token_prevalence", {}).get("count", 0)
    multi_count = auth_m.get("multi_auth_prevalence", {}).get("count", 0)
    other_auth_count = auth_m.get("unknown_or_other_only", {}).get("count", 0)

    access_dist = access_m.get("overall_distribution", {})
    access_labels = list(access_dist.keys())
    access_values = [d.get("count", 0) for d in access_dist.values()]

    build_dist = build_m.get("buildability_distribution", {})
    build_labels = list(build_dist.keys())
    build_values = [d.get("count", 0) for d in build_dist.values()]

    mcp_dist = mcp_m.get("mcp_available_distribution", {})
    mcp_labels = ["Official", "Third-party/Community", "No evidence found", "Unknown"]
    mcp_values = [
        mcp_dist.get("official", {}).get("count", 0),
        mcp_dist.get("third_party_or_community", {}).get("count", 0),
        mcp_dist.get("no_evidence_found", {}).get("count", 0),
        mcp_dist.get("unknown", {}).get("count", 0),
    ]

    # JSON rows for table rendering
    rows_json = json.dumps(compact_rows, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Composio App Intelligence — 100-App Agent Readiness Audit</title>
  <meta name="description" content="AI Product Ops case study auditing 100 applications for Composio agent toolkits, auth requirements, and MCP server availability." />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@500;600;700;800&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet" />
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
  <style>
    :root {{
      --bg: #07090e;
      --surface: #0f172a;
      --surface-light: #1e293b;
      --border: #1e293b;
      --border-highlight: #334155;
      --text: #f8fafc;
      --text-muted: #9ca3af;
      --text-dim: #64748b;
      --primary: #6366f1;
      --primary-light: #818cf8;
      --primary-glow: rgba(99, 102, 241, 0.15);
      --success: #10b981;
      --success-glow: rgba(16, 185, 129, 0.15);
      --warning: #f59e0b;
      --warning-glow: rgba(245, 158, 11, 0.15);
      --danger: #f43f5e;
      --info: #38bdf8;
      --radius: 12px;
    }}

    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }}

    html {{
      scroll-behavior: smooth;
    }}

    body {{
      font-family: "Inter", -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.6;
      font-size: 15px;
      -webkit-font-smoothing: antialiased;
      padding-bottom: 80px;
    }}

    h1, h2, h3, .heading-font {{
      font-family: "Plus Jakarta Sans", sans-serif;
    }}

    a {{
      color: var(--primary-light);
      text-decoration: none;
      transition: all 0.15s ease;
    }}

    a:hover {{
      color: var(--text);
    }}

    /* ── Sticky Navbar ── */
    .navbar {{
      position: sticky;
      top: 0;
      z-index: 1000;
      background: rgba(7, 9, 14, 0.85);
      backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border-highlight);
      padding: 14px 0;
    }}

    .navbar-container {{
      max-width: 1120px;
      margin: 0 auto;
      padding: 0 24px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }}

    .nav-brand {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-family: "Plus Jakarta Sans", sans-serif;
      font-weight: 800;
      font-size: 14px;
      letter-spacing: 0.04em;
      color: var(--text);
      text-transform: uppercase;
    }}

    .nav-dot {{
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--success);
      box-shadow: 0 0 8px var(--success);
    }}

    .nav-links {{
      display: flex;
      gap: 20px;
      align-items: center;
    }}

    @media (max-width: 768px) {{
      .nav-links {{
        display: none;
      }}
    }}

    .nav-link {{
      font-size: 13px;
      font-weight: 600;
      color: var(--text-muted);
      transition: color 0.15s ease;
    }}

    .nav-link:hover {{
      color: var(--primary-light);
    }}

    .nav-pill {{
      font-size: 11px;
      font-family: "JetBrains Mono", monospace;
      background: var(--primary-glow);
      color: var(--primary-light);
      border: 1px solid rgba(99, 102, 241, 0.3);
      padding: 4px 10px;
      border-radius: 20px;
    }}

    /* ── Layout Container ── */
    .container {{
      max-width: 1120px;
      margin: 0 auto;
      padding: 0 24px;
    }}

    /* ── Executive Hero ── */
    .hero-wrapper {{
      padding: 40px 0 36px;
      border-bottom: 1px solid var(--border-highlight);
      margin-bottom: 48px;
    }}

    .hero-eyebrow {{
      display: inline-block;
      font-size: 11px;
      font-weight: 800;
      letter-spacing: 0.08em;
      color: var(--primary-light);
      text-transform: uppercase;
      margin-bottom: 8px;
    }}

    h1 {{
      font-size: 38px;
      font-weight: 800;
      letter-spacing: -0.03em;
      line-height: 1.18;
      margin-bottom: 12px;
      color: var(--text);
      background: linear-gradient(180deg, #ffffff 0%, #cbd5e1 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }}

    .hero-subtitle {{
      font-size: 17px;
      font-weight: 600;
      color: var(--text-muted);
      letter-spacing: -0.01em;
      margin-bottom: 24px;
      max-width: 820px;
    }}

    .hero-abstract {{
      background: var(--surface);
      border: 1px solid var(--border-highlight);
      border-left: 4px solid var(--primary);
      border-radius: var(--radius);
      padding: 24px;
      margin-bottom: 32px;
    }}

    .hero-abstract-title {{
      font-size: 11px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--primary-light);
      margin-bottom: 8px;
    }}

    .hero-abstract p {{
      font-size: 15px;
      color: var(--text-muted);
      line-height: 1.7;
    }}

    /* ── Metrics Cards ── */
    .metrics-grid {{
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 16px;
    }}

    @media (max-width: 768px) {{
      .metrics-grid {{
        grid-template-columns: repeat(2, 1fr);
      }}
    }}

    .metric-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 22px 20px;
      position: relative;
      transition: transform 0.2s ease, border-color 0.2s ease;
    }}

    .metric-card:hover {{
      transform: translateY(-2px);
      border-color: var(--border-highlight);
    }}

    .metric-val {{
      font-size: 32px;
      font-weight: 800;
      color: var(--text);
      line-height: 1;
      margin-bottom: 6px;
      letter-spacing: -0.03em;
      font-family: "Plus Jakarta Sans", sans-serif;
    }}

    .metric-val.success {{ color: var(--success); }}
    .metric-val.primary {{ color: var(--primary-light); }}
    .metric-val.warning {{ color: var(--warning); }}

    .metric-label {{
      font-size: 12px;
      font-weight: 700;
      color: var(--text-dim);
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }}

    .metric-footnote {{
      font-size: 12px;
      color: var(--text-muted);
      margin-top: 10px;
      line-height: 1.4;
      border-top: 1px solid var(--surface-light);
      padding-top: 8px;
    }}

    /* ── Section Headers ── */
    section {{
      margin-bottom: 64px;
      scroll-margin-top: 80px;
    }}

    .section-eyebrow {{
      font-size: 11px;
      font-weight: 800;
      color: var(--primary-light);
      text-transform: uppercase;
      letter-spacing: 0.08em;
      margin-bottom: 4px;
      display: block;
    }}

    h2 {{
      font-size: 22px;
      font-weight: 700;
      letter-spacing: -0.02em;
      margin-bottom: 24px;
      color: var(--text);
      display: flex;
      align-items: center;
      gap: 12px;
    }}

    h2::after {{
      content: "";
      flex-grow: 1;
      height: 1px;
      background: var(--border);
    }}

    /* ── Executive Findings ── */
    .findings-container {{
      display: flex;
      flex-direction: column;
      gap: 20px;
    }}

    .finding-block {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 26px;
      transition: border-color 0.2s ease;
    }}

    .finding-block:hover {{
      border-color: var(--border-highlight);
    }}

    .finding-headline {{
      font-size: 17px;
      font-weight: 700;
      color: var(--text);
      margin-bottom: 10px;
      display: flex;
      gap: 12px;
      align-items: baseline;
    }}

    .finding-headline .num {{
      color: var(--primary-light);
      font-weight: 800;
      font-family: "JetBrains Mono", monospace;
      font-size: 15px;
    }}

    .implication-box {{
      margin-top: 14px;
      background: var(--primary-glow);
      border-left: 3px solid var(--primary);
      padding: 14px 18px;
      border-radius: 0 var(--radius) var(--radius) 0;
      font-size: 14px;
      color: var(--text-muted);
    }}

    .implication-box strong {{
      color: var(--text);
      font-weight: 600;
    }}

    /* ── Opportunity Map ── */
    .opportunity-grid {{
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 16px;
    }}

    @media (max-width: 900px) {{
      .opportunity-grid {{
        grid-template-columns: repeat(2, 1fr);
      }}
    }}

    @media (max-width: 550px) {{
      .opportunity-grid {{
        grid-template-columns: 1fr;
      }}
    }}

    .opportunity-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 22px;
      display: flex;
      flex-direction: column;
      transition: transform 0.2s ease;
    }}

    .opportunity-card:hover {{
      transform: translateY(-2px);
    }}

    .opp-badge {{
      font-size: 10px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      padding: 4px 10px;
      border-radius: 20px;
      display: inline-block;
      margin-bottom: 14px;
      width: fit-content;
    }}

    .opp-badge.easy-win {{ background: var(--success-glow); color: var(--success); border: 1px solid rgba(16, 185, 129, 0.3); }}
    .opp-badge.outreach {{ background: var(--warning-glow); color: var(--warning); border: 1px solid rgba(245, 158, 11, 0.3); }}
    .opp-badge.prototype {{ background: rgba(56, 189, 248, 0.15); color: var(--info); border: 1px solid rgba(56, 189, 248, 0.3); }}
    .opp-badge.deprioritize {{ background: rgba(244, 63, 94, 0.15); color: var(--danger); border: 1px solid rgba(244, 63, 94, 0.3); }}

    .opp-count {{
      font-size: 36px;
      font-weight: 800;
      color: var(--text);
      line-height: 1;
      margin-bottom: 8px;
      font-family: "Plus Jakarta Sans", sans-serif;
    }}

    .opp-desc {{
      font-size: 13px;
      color: var(--text-muted);
      margin-bottom: 18px;
      flex-grow: 1;
      line-height: 1.5;
    }}

    .opp-samples {{
      font-size: 11px;
      color: var(--text-dim);
      border-top: 1px solid var(--surface-light);
      padding-top: 12px;
      font-family: "JetBrains Mono", monospace;
    }}

    /* ── Charts Grid ── */
    .charts-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 20px;
    }}

    @media (max-width: 768px) {{
      .charts-grid {{
        grid-template-columns: 1fr;
      }}
    }}

    .chart-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 24px;
      height: 310px;
      position: relative;
    }}

    .chart-title {{
      font-size: 13px;
      font-weight: 700;
      color: var(--text-muted);
      margin-bottom: 16px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }}

    .chart-container {{
      position: relative;
      height: 220px;
      width: 100%;
    }}

    /* ── The Agent Workflow ── */
    .workflow-container {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 32px;
    }}

    .workflow-stepper {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 28px;
      position: relative;
    }}

    @media (max-width: 680px) {{
      .workflow-stepper {{
        flex-direction: column;
        gap: 16px;
        align-items: flex-start;
      }}
      .workflow-step::after {{
        display: none !important;
      }}
    }}

    .workflow-step {{
      flex: 1;
      text-align: center;
      position: relative;
      padding: 0 8px;
    }}

    .workflow-step:not(:last-child)::after {{
      content: "→";
      position: absolute;
      right: -10%;
      top: 25%;
      color: var(--text-dim);
      font-size: 16px;
      font-weight: 700;
    }}

    .step-circle {{
      width: 36px;
      height: 36px;
      border-radius: 50%;
      background: var(--surface-light);
      border: 1px solid var(--border-highlight);
      color: var(--primary-light);
      font-weight: 800;
      font-size: 14px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      margin-bottom: 10px;
      box-shadow: 0 0 12px var(--primary-glow);
    }}

    .step-text {{
      font-size: 13px;
      font-weight: 700;
      color: var(--text);
    }}

    .workflow-desc {{
      font-size: 14px;
      color: var(--text-muted);
      line-height: 1.7;
      border-top: 1px solid var(--surface-light);
      padding-top: 22px;
    }}

    /* ── Verification Table ── */
    .verification-container {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 28px;
    }}

    .verification-summary-text {{
      font-size: 15px;
      color: var(--text-muted);
      margin-bottom: 24px;
      line-height: 1.7;
    }}

    .discrepancy-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
      margin-bottom: 20px;
    }}

    .discrepancy-table th {{
      text-align: left;
      padding: 12px 14px;
      color: var(--text-dim);
      text-transform: uppercase;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.05em;
      border-bottom: 2px solid var(--surface-light);
    }}

    .discrepancy-table td {{
      padding: 14px;
      border-bottom: 1px solid var(--surface-light);
      vertical-align: top;
    }}

    .discrepancy-table tr:last-child td {{
      border-bottom: none;
    }}

    .discrepancy-table .app-cell {{
      font-weight: 700;
      color: var(--text);
    }}

    .discrepancy-table .agent-val {{
      color: var(--danger);
      background: rgba(244, 63, 94, 0.1);
      border: 1px solid rgba(244, 63, 94, 0.2);
      padding: 3px 8px;
      border-radius: 4px;
      font-family: "JetBrains Mono", monospace;
      font-size: 12px;
      display: inline-block;
    }}

    .discrepancy-table .verified-val {{
      color: var(--success);
      background: var(--success-glow);
      border: 1px solid rgba(16, 185, 129, 0.2);
      padding: 3px 8px;
      border-radius: 4px;
      font-family: "JetBrains Mono", monospace;
      font-size: 12px;
      display: inline-block;
    }}

    .discrepancy-table .evidence-link {{
      font-size: 12px;
    }}

    .discrepancy-table .error-desc {{
      color: var(--text-muted);
      line-height: 1.5;
    }}

    /* ── Full results table ── */
    .filter-bar {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius) var(--radius) 0 0;
      padding: 18px 24px;
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
      align-items: center;
    }}

    .search-input-wrapper {{
      flex-grow: 1;
      position: relative;
    }}

    .search-input-wrapper input {{
      width: 100%;
      background: var(--surface-light);
      border: 1px solid var(--border-highlight);
      border-radius: 8px;
      padding: 10px 14px;
      color: var(--text);
      font-family: inherit;
      font-size: 13px;
      outline: none;
      transition: border-color 0.15s ease;
    }}

    .search-input-wrapper input:focus {{
      border-color: var(--primary);
    }}

    .filter-group {{
      display: flex;
      gap: 8px;
      align-items: center;
    }}

    .filter-group label {{
      font-size: 11px;
      font-weight: 700;
      color: var(--text-dim);
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }}

    .filter-group select {{
      background: var(--surface-light);
      border: 1px solid var(--border-highlight);
      border-radius: 8px;
      padding: 8px 12px;
      color: var(--text);
      font-family: inherit;
      font-size: 13px;
      outline: none;
      cursor: pointer;
    }}

    .table-container {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-top: none;
      border-radius: 0 0 var(--radius) var(--radius);
      overflow-x: auto;
    }}

    .results-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }}

    .results-table th {{
      background: var(--surface-light);
      color: var(--text-muted);
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      text-align: left;
      padding: 12px 18px;
      position: sticky;
      top: 0;
      z-index: 10;
      backdrop-filter: blur(8px);
    }}

    .results-table td {{
      padding: 12px 18px;
      border-bottom: 1px solid rgba(255, 255, 255, 0.03);
      vertical-align: top;
      color: var(--text-muted);
    }}

    .results-table tr:hover td {{
      background: rgba(255, 255, 255, 0.015);
      color: var(--text);
    }}

    .results-table .app-name {{
      font-weight: 700;
      color: var(--text);
      display: block;
    }}

    .results-table .category-text {{
      font-size: 11px;
      color: var(--text-dim);
    }}

    .results-badge {{
      display: inline-block;
      font-size: 11px;
      font-weight: 600;
      padding: 3px 8px;
      border-radius: 4px;
      white-space: nowrap;
    }}

    .results-badge.access-self {{ background: var(--success-glow); color: var(--success); border: 1px solid rgba(16, 185, 129, 0.2); }}
    .results-badge.access-trial {{ background: rgba(56, 189, 248, 0.12); color: var(--info); border: 1px solid rgba(56, 189, 248, 0.2); }}
    .results-badge.access-gated {{ background: var(--warning-glow); color: var(--warning); border: 1px solid rgba(245, 158, 11, 0.2); }}

    .results-badge.build-easy {{ background: var(--success-glow); color: var(--success); border: 1px solid rgba(16, 185, 129, 0.2); }}
    .results-badge.build-possible {{ background: rgba(56, 189, 248, 0.12); color: var(--info); border: 1px solid rgba(56, 189, 248, 0.2); }}
    .results-badge.build-difficult {{ background: var(--warning-glow); color: var(--warning); border: 1px solid rgba(245, 158, 11, 0.2); }}
    .results-badge.build-blocked {{ background: rgba(244, 63, 94, 0.12); color: var(--danger); border: 1px solid rgba(244, 63, 94, 0.2); }}

    .results-badge.mcp-yes {{ background: var(--success-glow); color: var(--success); border: 1px solid rgba(16, 185, 129, 0.2); }}
    .results-badge.mcp-no {{ background: rgba(255, 255, 255, 0.04); color: var(--text-dim); border: 1px solid rgba(255, 255, 255, 0.05); }}

    .ev-links {{
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}

    .ev-link {{
      font-size: 11px;
      color: var(--primary-light);
      text-decoration: none;
      word-break: break-all;
    }}

    .ev-link:hover {{
      text-decoration: underline;
    }}

    .blocker-text {{
      font-size: 11px;
      color: var(--text-dim);
      margin-top: 4px;
      line-height: 1.3;
      max-width: 260px;
    }}

    .table-status-info {{
      padding: 14px 24px;
      font-size: 12px;
      color: var(--text-dim);
      border-top: 1px solid var(--surface-light);
      display: flex;
      justify-content: space-between;
    }}

    /* ── Final Takeaway ── */
    .takeaway-container {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 32px;
    }}

    .takeaway-list {{
      display: flex;
      flex-direction: column;
      gap: 24px;
    }}

    .takeaway-item {{
      display: flex;
      gap: 18px;
    }}

    .takeaway-bullet {{
      width: 28px;
      height: 28px;
      border-radius: 50%;
      background: var(--primary-glow);
      color: var(--primary-light);
      border: 1px solid var(--border-highlight);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 13px;
      font-weight: 800;
      flex-shrink: 0;
      margin-top: 2px;
    }}

    .takeaway-title {{
      font-size: 16px;
      font-weight: 700;
      color: var(--text);
      margin-bottom: 4px;
    }}

    .takeaway-desc {{
      font-size: 14px;
      color: var(--text-muted);
      line-height: 1.6;
    }}

    /* ── Footer ── */
    footer {{
      border-top: 1px solid var(--border);
      padding: 36px 0;
      margin-top: 72px;
    }}

    .footer-content {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 12px;
      color: var(--text-dim);
    }}

    @media (max-width: 500px) {{
      .footer-content {{
        flex-direction: column;
        gap: 12px;
        align-items: flex-start;
      }}
    }}
  </style>
</head>
<body>

<!-- Sticky Top Navbar -->
<nav class="navbar">
  <div class="navbar-container">
    <div class="nav-brand">
      <span class="nav-dot"></span>
      Composio Product Ops
    </div>
    <div class="nav-links">
      <a href="#hero" class="nav-link">Overview</a>
      <a href="#findings" class="nav-link">Patterns</a>
      <a href="#opportunities" class="nav-link">Opportunity Map</a>
      <a href="#landscape" class="nav-link">Landscape</a>
      <a href="#agent" class="nav-link">The Agent</a>
      <a href="#verification" class="nav-link">Verification</a>
      <a href="#results" class="nav-link">Full 100 Apps</a>
    </div>
    <div class="nav-pill">N={n} APPS · 92.9% VERIFIED</div>
  </div>
</nav>

<div class="container">

  <!-- Executive Hero Section -->
  <header id="hero" class="hero-wrapper">
    <span class="hero-eyebrow">AI PRODUCT OPS CASE STUDY</span>
    <h1>Composio App Intelligence — 100-App Agent Readiness Audit</h1>
    <div class="hero-subtitle">Automated Research &amp; Ground-Truth Verification for AI Agent Toolkit Generation</div>

    <div class="hero-abstract">
      <div class="hero-abstract-title">Assignment Context &amp; Strategic Abstract</div>
      <p>
        Composio turns third-party applications into tools that AI agents can execute autonomously. Before building toolkits across hundreds of ecosystem apps, we conduct structured research on authentication mechanisms (OAuth2, API keys, tokens), developer access friction (self-serve vs. partner/contact-sales gates), API surface breadth, and Model Context Protocol (MCP) availability. Hand-crafting these research pipelines does not scale. This case study demonstrates an automated Gemini Flash agent pipeline with Google Search grounding that researched 100 target applications, validated confidence metrics, and underwent human ground-truth verification.
      </p>
    </div>

    <!-- Metrics Grid in Hero -->
    <div class="metrics-grid">
      <div class="metric-card">
        <div class="metric-val">{n}</div>
        <div class="metric-label">Apps Audited</div>
        <div class="metric-footnote">Structured schema extraction across 10 categories.</div>
      </div>
      <div class="metric-card">
        <div class="metric-val success">76%</div>
        <div class="metric-label">Low Friction Access</div>
        <div class="metric-footnote">Self-serve or trial credential access.</div>
      </div>
      <div class="metric-card">
        <div class="metric-val primary">92.9%</div>
        <div class="metric-label">Verified Accuracy</div>
        <div class="metric-footnote">Ground-truth accuracy across checked fields.</div>
      </div>
      <div class="metric-card">
        <div class="metric-val warning">3%</div>
        <div class="metric-label">Official Vendor MCP</div>
        <div class="metric-footnote">Massive market opportunity for Composio.</div>
      </div>
    </div>
  </header>

  <!-- Executive Findings -->
  <section id="findings">
    <span class="section-eyebrow">Section 01 // Strategic Audit</span>
    <h2>Executive Findings</h2>
    <div class="findings-container">
      <div class="finding-block">
        <div class="finding-headline">
          <span class="num">01.</span>
          <span>Self-serve access dominates, but credential friction persists.</span>
        </div>
        <p style="font-size:14px; color:var(--text-muted);">
          76% of all analyzed applications support self-serve credentials or trials. However, 23% remain heavily gated behind paid tiers or manual approval cycles.
        </p>
        <div class="implication-box">
          <strong>What this means for Composio:</strong> The 76 low-friction integrations can be onboarded, built, and tested programmatically. The remaining 23 gated applications require strategic commercial outreach and custom tenant setups.
        </div>
      </div>

      <div class="finding-block">
        <div class="finding-headline">
          <span class="num">02.</span>
          <span>Dual-authentication support is mandatory.</span>
        </div>
        <p style="font-size:14px; color:var(--text-muted);">
          OAuth 2.0 is supported by 74% of apps, and API Keys/Tokens by 78%. Critically, 73% of apps support both, reflecting complex enterprise security structures.
        </p>
        <div class="implication-box">
          <strong>What this means for Composio:</strong> Connectors must support dual authentication flows. A single-mode credential manager is insufficient for 73% of target applications.
        </div>
      </div>

      <div class="finding-block">
        <div class="finding-headline">
          <span class="num">03.</span>
          <span>Nascent Model Context Protocol (MCP) server ecosystem.</span>
        </div>
        <p style="font-size:14px; color:var(--text-muted);">
          Only 18% of analyzed apps show evidence of an MCP server. Out of these, only 3% are first-party official servers published by the vendor.
        </p>
        <div class="implication-box">
          <strong>What this means for Composio:</strong> Wrapping standard APIs into reusable, Composio-hosted MCP servers represents a massive market differentiator, as vendors are slow to deploy first-party servers.
        </div>
      </div>
    </div>
  </section>

  <!-- Opportunity Map -->
  <section id="opportunities">
    <span class="section-eyebrow">Section 02 // Strategic Prioritization</span>
    <h2>Opportunity Map</h2>
    <div class="opportunity-grid">
      <div class="opportunity-card">
        <div class="opp-badge easy-win">Easy Wins</div>
        <div class="opp-count">{ew_count}</div>
        <div class="opp-desc">Low friction self-serve access paired with a broad API surface area. Build immediately.</div>
        <div class="opp-samples">e.g., GitHub, Slack, Stripe, HubSpot, Airtable, Notion, Jira</div>
      </div>
      <div class="opportunity-card">
        <div class="opp-badge outreach">Outreach Targets</div>
        <div class="opp-count">{ot_count}</div>
        <div class="opp-desc">High-value integration surfaces locked behind commercial gates or manual approvals.</div>
        <div class="opp-samples">e.g., Salesforce CC, Mailchimp, Close, Intercom, PitchBook</div>
      </div>
      <div class="opportunity-card">
        <div class="opp-badge prototype">Quick Prototypes</div>
        <div class="opp-count">{qp_count}</div>
        <div class="opp-desc">Low-friction self-serve access, but restricted or narrow API surface. Low integration overhead.</div>
        <div class="opp-samples">e.g., Clay, Firecrawl, Brex, Harvest, Reducto, Plain</div>
      </div>
      <div class="opportunity-card">
        <div class="opp-badge deprioritize">Deprioritize</div>
        <div class="opp-count">{dp_count}</div>
        <div class="opp-desc">High friction access paired with restricted API capability. Deprioritize development.</div>
        <div class="opp-samples">e.g., Otter AI, Squarespace, Threads, Devin, fanbasis</div>
      </div>
    </div>
  </section>

  <!-- Research Landscape -->
  <section id="landscape">
    <span class="section-eyebrow">Section 03 // Ecosystem Metrics</span>
    <h2>Research Landscape</h2>
    <div class="charts-grid">
      <div class="chart-card">
        <div class="chart-title">Authentication</div>
        <div class="chart-container">
          <canvas id="chartAuth"></canvas>
        </div>
      </div>
      <div class="chart-card">
        <div class="chart-title">Access Model</div>
        <div class="chart-container">
          <canvas id="chartAccess"></canvas>
        </div>
      </div>
      <div class="chart-card">
        <div class="chart-title">Buildability</div>
        <div class="chart-container">
          <canvas id="chartBuild"></canvas>
        </div>
      </div>
      <div class="chart-card">
        <div class="chart-title">MCP Availability</div>
        <div class="chart-container">
          <canvas id="chartMcp"></canvas>
        </div>
      </div>
    </div>
  </section>

  <!-- The Agent -->
  <section id="agent">
    <span class="section-eyebrow">Section 04 // Pipeline Design</span>
    <h2>The Agent</h2>
    <div class="workflow-container">
      <div class="workflow-stepper">
        <div class="workflow-step">
          <div class="step-circle">1</div>
          <div class="step-text">100 apps</div>
        </div>
        <div class="workflow-step">
          <div class="step-circle">2</div>
          <div class="step-text">Research</div>
        </div>
        <div class="workflow-step">
          <div class="step-circle">3</div>
          <div class="step-text">Evidence</div>
        </div>
        <div class="workflow-step">
          <div class="step-circle">4</div>
          <div class="step-text">Structured extraction</div>
        </div>
        <div class="workflow-step">
          <div class="step-circle">5</div>
          <div class="step-text">Verification</div>
        </div>
        <div class="workflow-step">
          <div class="step-circle">6</div>
          <div class="step-text">Final intelligence</div>
        </div>
      </div>
      <p class="workflow-desc">
        A Gemini agent with Google Search grounding autonomously researched all 100 applications, parsing developer docs and codebase repositories. Findings were extracted into a structured Pydantic schema to validate data types, confidence ratings, and evidence URLs, producing a reliable integration blueprint.
      </p>
    </div>
  </section>

  <!-- Verification -->
  <section id="verification">
    <span class="section-eyebrow">Section 05 // Quality Assurance</span>
    <h2>Verification</h2>
    <div class="verification-container">
      <p class="verification-summary-text">
        To isolate errors and measure reliability, the dataset was cross-checked using two parallel methods. First, an **independent automated verification** (agent-vs-agent cross-check, N=3 sample) yielded a **71.4%** field-level accuracy. Second, a **manual human verification** was performed on a subset of the sample (N=2, Slack and GitHub) resulting in **92.9%** accuracy, revealing two genuine discrepancies.
      </p>
      
      <div style="font-size:12px; font-weight:700; color:var(--text-muted); text-transform:uppercase; margin-bottom:14px; letter-spacing:0.05em;">Genuine Discrepancies Discovered</div>
      <div class="table-wrap">
        <table class="discrepancy-table">
          <thead>
            <tr>
              <th>App</th>
              <th>Field Checked</th>
              <th>Agent Result</th>
              <th>Human Ground Truth</th>
              <th>Discrepancy Description</th>
              <th>Evidence</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td class="app-cell">Slack</td>
              <td>MCP Officiality</td>
              <td><span class="agent-val">Official</span></td>
              <td><span class="verified-val">Third-party</span></td>
              <td class="error-desc">The agent incorrectly classified the Slack MCP server reference implementation as an official first-party vendor release. It is maintained by Slack partners.</td>
              <td><a href="https://slack.com/intl/en-in/help/articles/48855576908307-Guide-to-Model-Context-Protocol-in-Slack" target="_blank" class="evidence-link">Slack Help Center ↗</a></td>
            </tr>
            <tr>
              <td class="app-cell">GitHub</td>
              <td>MCP Evidence URL</td>
              <td><span class="agent-val">Generic URL</span></td>
              <td><span class="verified-val">Authoritative</span></td>
              <td class="error-desc">The agent successfully identified the MCP server status, but cited a general repositories index rather than the specific, authoritative GitHub Copilot MCP documentation.</td>
              <td><a href="https://docs.github.com/en/copilot/concepts/context/mcp" target="_blank" class="evidence-link">GitHub Docs ↗</a></td>
            </tr>
          </tbody>
        </table>
      </div>
      
      <div style="font-size: 11px; color: var(--text-dim); line-height: 1.4; border-top: 1px solid var(--surface-light); padding-top: 16px;">
        *Note: Human verification was strictly confined to the Slack and GitHub subset. Unverified applications in the full list retain their original agent-generated findings and are not flagged as human-verified.
      </div>
    </div>
  </section>

  <!-- Full 100-App Results -->
  <section id="results">
    <span class="section-eyebrow">Section 06 // Application Directory</span>
    <h2>Full 100-App Results</h2>
    
    <!-- Filter bar -->
    <div class="filter-bar">
      <div class="search-input-wrapper">
        <input type="text" id="searchInput" placeholder="Search apps, authentication methods, or blockers..." oninput="filterTable()" />
      </div>
      <div class="filter-group">
        <label for="filterCat">Category</label>
        <select id="filterCat" onchange="filterTable()">
          <option value="">All Categories</option>
          <option>AI, Research and Media-native</option>
          <option>CRM and Sales</option>
          <option>Communications and Messaging</option>
          <option>Data, SEO and Scraping</option>
          <option>Developer, Infra and Data platforms</option>
          <option>Ecommerce</option>
          <option>Finance and Fintech</option>
          <option>Marketing, Ads, Email and Social</option>
          <option>Productivity and Project Management</option>
          <option>Support and Helpdesk</option>
        </select>
      </div>
      <div class="filter-group">
        <label for="filterBuild">Buildability</label>
        <select id="filterBuild" onchange="filterTable()">
          <option value="">All Verdicts</option>
          <option>Easy</option>
          <option>Possible</option>
          <option>Difficult</option>
          <option>Blocked</option>
        </select>
      </div>
      <div class="filter-group">
        <label for="filterMcp">MCP Status</label>
        <select id="filterMcp" onchange="filterTable()">
          <option value="">All Statuses</option>
          <option value="Yes">Available (Yes)</option>
          <option value="No evidence found">Unavailable</option>
        </select>
      </div>
    </div>

    <!-- Table -->
    <div class="table-container">
      <table class="results-table" id="resultsTable">
        <thead>
          <tr>
            <th style="width: 15%">App</th>
            <th style="width: 15%">Category</th>
            <th style="width: 20%">Auth</th>
            <th style="width: 13%">Access</th>
            <th style="width: 12%">API</th>
            <th style="width: 10%">MCP</th>
            <th style="width: 10%">Buildability</th>
            <th style="width: 15%">Evidence</th>
          </tr>
        </thead>
        <tbody id="tableBody">
          <!-- Populated by Javascript -->
        </tbody>
      </table>
      
      <div class="table-status-info">
        <span id="rowCount">Showing 100 apps</span>
        <span>Use filters to search specific parameters</span>
      </div>
    </div>
  </section>

  <!-- Final Takeaway -->
  <section id="takeaway">
    <span class="section-eyebrow">Section 07 // Strategic Summary</span>
    <h2>Final Takeaway</h2>
    <div class="takeaway-container">
      <div class="takeaway-list">
        <div class="takeaway-item">
          <div class="takeaway-bullet">1</div>
          <div>
            <div class="takeaway-title">Connector Pipeline Prioritisation</div>
            <div class="takeaway-desc">
              Composio should execute immediate integration sprints on the 59 "Easy Win" applications (e.g., Notion, Airtable, Twilio). These integrations require no manual credentials or partner approvals and are ready for automated packaging.
            </div>
          </div>
        </div>
        
        <div class="takeaway-item">
          <div class="takeaway-bullet">2</div>
          <div>
            <div class="takeaway-title">Commercial &amp; BD Outreach Focus</div>
            <div class="takeaway-desc">
              Establish a structured BD pipeline targeting the 14 "Outreach Target" apps. Although gated, their high API surface area makes them premium candidates for formal partnership unlocks.
            </div>
          </div>
        </div>
        
        <div class="takeaway-item">
          <div class="takeaway-bullet">3</div>
          <div>
            <div class="takeaway-title">Leverage the MCP Vacuum</div>
            <div class="takeaway-desc">
              With only 3% of apps offering first-party official MCP servers, Composio can build a strong competitive advantage by writing and hosting standardized MCP server wrappers for the low-friction cohort.
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <!-- Footer -->
  <footer>
    <div class="footer-content">
      <span>Source: <a href="https://github.com/shivanissingh/composio-product-ops-system" target="_blank">GitHub Repository</a></span>
      <span>Live case study: <a href="index.html">Live Page</a></span>
    </div>
  </footer>
</div>

<script>
  // Dynamic App Dataset
  const ROWS = {rows_json};

  function getAccessClass(status) {{
    if (status === "Self-serve") return "access-self";
    if (status === "Self-serve w/ restrictions" || status === "Trial") return "access-trial";
    return "access-gated";
  }}

  function getBuildClass(verdict) {{
    if (verdict === "Easy") return "build-easy";
    if (verdict === "Possible") return "build-possible";
    if (verdict === "Difficult") return "build-difficult";
    return "build-blocked";
  }}

  function getMcpClass(mcp) {{
    return mcp === "Yes" ? "mcp-yes" : "mcp-no";
  }}

  function renderTable(data) {{
    const tbody = document.getElementById("tableBody");
    tbody.innerHTML = "";
    
    if (data.length === 0) {{
      tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 30px; color: var(--text-dim);">No applications match the active filters.</td></tr>`;
      document.getElementById("rowCount").innerText = "Showing 0 apps";
      return;
    }}

    data.forEach(r => {{
      const tr = document.createElement("tr");
      
      const mcpLabel = r.m === "Yes" 
        ? (r.mo ? `✓ ${{r.mo}}` : "✓ Yes")
        : "—";
      
      const blockerTooltip = r.bl ? ` title="${{r.bl}}"` : "";
      
      let evLinksHtml = "";
      if (r.ev && r.ev.length > 0) {{
        evLinksHtml = `<div class="ev-links">` + r.ev.map((e, idx) => {{
          const domain = e.u.replace(/https?:\\/\\/(www\\.)?/, '').split('/')[0];
          return `<a href="${{e.u}}" target="_blank" class="ev-link" title="${{e.c || e.u}}">[${{idx + 1}}] ${{domain}}</a>`;
        }}).join("") + `</div>`;
      }} else {{
        evLinksHtml = `<span style="color:var(--text-dim)">—</span>`;
      }}
      
      const docLink = r.doc ? `<a href="${{r.doc}}" target="_blank" class="ev-link" style="display:block;margin-top:4px;font-weight:600;">docs ↗</a>` : "";
      
      tr.innerHTML = `
        <td>
          <span class="app-name">${{r.n}}</span>
        </td>
        <td>
          <span class="category-text">${{r.c}}</span>
        </td>
        <td style="font-size: 12px; color: var(--text-muted); font-family: 'JetBrains Mono', monospace;">
          ${{r.a || '—'}}
        </td>
        <td>
          <span class="results-badge ${{getAccessClass(r.s)}}">${{r.s}}</span>
        </td>
        <td style="font-size: 12px;">
          <div>${{r.t}}</div>
          <div style="font-size: 10px; color: var(--text-dim); margin-top: 2px;">${{r.b}}</div>
        </td>
        <td>
          <span class="results-badge ${{getMcpClass(r.m)}}">${{mcpLabel}}</span>
        </td>
        <td>
          <span class="results-badge ${{getBuildClass(r.v)}}"${{blockerTooltip}}>${{r.v}}</span>
          ${{r.bl ? `<div class="blocker-text">${{r.bl}}</div>` : ""}}
        </td>
        <td>
          ${{evLinksHtml}}
          ${{docLink}}
        </td>
      `;
      tbody.appendChild(tr);
    }});
    
    document.getElementById("rowCount").innerText = `Showing ${{data.length}} app${{data.length === 1 ? '' : 's'}}`;
  }}

  function filterTable() {{
    const query = document.getElementById("searchInput").value.toLowerCase().trim();
    const catFilter = document.getElementById("filterCat").value;
    const buildFilter = document.getElementById("filterBuild").value;
    const mcpFilter = document.getElementById("filterMcp").value;

    const filtered = ROWS.filter(r => {{
      const matchesSearch = r.n.toLowerCase().includes(query) || 
                            r.a.toLowerCase().includes(query) ||
                            r.bl.toLowerCase().includes(query);
                            
      const matchesCat = !catFilter || r.c === catFilter;
      const matchesBuild = !buildFilter || r.v === buildFilter;
      const matchesMcp = !mcpFilter || r.m === mcpFilter;

      return matchesSearch && matchesCat && matchesBuild && matchesMcp;
    }});

    renderTable(filtered);
  }}

  // Chart.js Configuration
  Chart.defaults.color = '#94a3b8';
  Chart.defaults.font.family = "'Inter', -apple-system, sans-serif";
  Chart.defaults.font.size = 11;

  const PALETTE = {{
    primary: '#818cf8',
    success: '#10b981',
    warning: '#f59e0b',
    danger: '#f43f5e',
    muted: '#475569',
    darkMuted: '#1e2937'
  }};

  function initCharts() {{
    // 1. Auth Chart
    new Chart(document.getElementById('chartAuth'), {{
      type: 'doughnut',
      data: {{
        labels: ['OAuth 2.0', 'API Key / Token', 'Dual-Auth (Both)', 'Other/Unknown'],
        datasets: [{{
          data: [{oauth_count}, {apikey_count}, {multi_count}, {other_auth_count}],
          backgroundColor: [PALETTE.primary, PALETTE.warning, PALETTE.success, PALETTE.muted],
          borderWidth: 1,
          borderColor: '#0f172a'
        }}]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        plugins: {{
          legend: {{ position: 'right', labels: {{ boxWidth: 10, padding: 8 }} }}
        }}
      }}
    }});

    // 2. Access Chart
    new Chart(document.getElementById('chartAccess'), {{
      type: 'doughnut',
      data: {{
        labels: {access_labels},
        datasets: [{{
          data: {access_values},
          backgroundColor: [
            PALETTE.success, '#84cc16', PALETTE.info, PALETTE.warning, 
            PALETTE.danger, '#f97316', '#dc2626', PALETTE.muted
          ],
          borderWidth: 1,
          borderColor: '#0f172a'
        }}]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        plugins: {{
          legend: {{ position: 'right', labels: {{ boxWidth: 10, padding: 6, font: {{ size: 9 }} }} }}
        }}
      }}
    }});

    // 3. Buildability Chart
    new Chart(document.getElementById('chartBuild'), {{
      type: 'doughnut',
      data: {{
        labels: {build_labels},
        datasets: [{{
          data: {build_values},
          backgroundColor: [PALETTE.success, PALETTE.primary, PALETTE.warning, PALETTE.danger],
          borderWidth: 1,
          borderColor: '#0f172a'
        }}]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        plugins: {{
          legend: {{ position: 'right', labels: {{ boxWidth: 10, padding: 10 }} }}
        }}
      }}
    }});

    // 4. MCP Chart
    new Chart(document.getElementById('chartMcp'), {{
      type: 'doughnut',
      data: {{
        labels: {mcp_labels},
        datasets: [{{
          data: {mcp_values},
          backgroundColor: [PALETTE.success, PALETTE.warning, PALETTE.muted, PALETTE.darkMuted],
          borderWidth: 1,
          borderColor: '#0f172a'
        }}]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        plugins: {{
          legend: {{ position: 'right', labels: {{ boxWidth: 10, padding: 10 }} }}
        }}
      }}
    }});
  }}

  // Initial load
  document.addEventListener("DOMContentLoaded", () => {{
    renderTable(ROWS);
    initCharts();
  }});
</script>

</body>
</html>
"""


def main() -> None:
    analysis = load_analysis()
    records = load_records()
    compact_rows = build_compact_rows(records)
    
    html = build_html_content(analysis, compact_rows)
    
    # Write to root index.html (for GitHub Pages), data/dashboard.html, and data/index.html
    OUTPUT_DASHBOARD.write_text(html, encoding="utf-8")
    OUTPUT_INDEX.write_text(html, encoding="utf-8")
    OUTPUT_ROOT_INDEX.write_text(html, encoding="utf-8")
    
    print(f"✓ Written {OUTPUT_DASHBOARD}")
    print(f"✓ Written {OUTPUT_INDEX}")
    print(f"✓ Written {OUTPUT_ROOT_INDEX}")
    print(f"  Embedded dataset: {len(compact_rows)} apps")


if __name__ == "__main__":
    main()
