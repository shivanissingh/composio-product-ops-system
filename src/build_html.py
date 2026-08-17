"""
build_html.py — Generate the static Product Ops HTML dashboard.

Reads:  data/analysis.json
Writes: data/dashboard.html

Usage:
    python -m src.build_html
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"
ANALYSIS_PATH = DATA_DIR / "analysis.json"
OUTPUT_PATH = DATA_DIR / "dashboard.html"


def load_analysis() -> dict:
    if not ANALYSIS_PATH.exists():
        raise FileNotFoundError(
            "data/analysis.json not found — run src/analyze.py first."
        )
    return json.loads(ANALYSIS_PATH.read_text(encoding="utf-8"))


def _pct_bar(pct: float, color: str = "#6366f1") -> str:
    return (
        f'<div class="bar-track">'
        f'<div class="bar-fill" style="width:{min(pct,100):.1f}%;background:{color}"></div>'
        f'</div>'
    )


def _badge(label: str, color: str = "#6366f1") -> str:
    return f'<span class="badge" style="background:{color}20;color:{color};border:1px solid {color}40">{label}</span>'


QUADRANT_COLORS = {
    "Easy Win":        "#22c55e",
    "Outreach Target": "#f59e0b",
    "Quick Prototype": "#6366f1",
    "Deprioritize":    "#ef4444",
    "Unclassified":    "#64748b",
}

CONFIDENCE_COLORS = {
    "High":   "#22c55e",
    "Medium": "#f59e0b",
    "Low":    "#ef4444",
    "Unknown":"#64748b",
}

BUILDABILITY_COLORS = {
    "Easy":      "#22c55e",
    "Possible":  "#6366f1",
    "Difficult": "#f59e0b",
    "Blocked":   "#ef4444",
    "Unknown":   "#64748b",
}

MCP_COLORS = {
    "official":              "#22c55e",
    "third_party_or_community": "#f59e0b",
    "no_evidence_found":     "#ef4444",
    "unknown":               "#64748b",
}


def render_stat_card(title: str, value: str, sub: str = "", color: str = "#6366f1") -> str:
    return f"""
    <div class="stat-card">
      <div class="stat-label">{title}</div>
      <div class="stat-value" style="color:{color}">{value}</div>
      {f'<div class="stat-sub">{sub}</div>' if sub else ''}
    </div>"""


def render_dist_table(dist: dict, title: str, color_map: dict | None = None) -> str:
    if not dist:
        return f'<p class="empty">No data for {title}.</p>'
    rows = ""
    for k, v in list(dist.items())[:12]:
        count = v.get("count", 0) if isinstance(v, dict) else v
        pct = v.get("pct", 0.0) if isinstance(v, dict) else 0.0
        color = (color_map or {}).get(k, "#6366f1")
        rows += f"""
        <tr>
          <td><span class="dot" style="background:{color}"></span>{k}</td>
          <td class="num">{count}</td>
          <td class="num">{pct:.1f}%</td>
          <td class="bar-cell">{_pct_bar(pct, color)}</td>
        </tr>"""
    return f"""
    <div class="table-wrap">
      <table class="dist-table">
        <thead><tr><th>{title}</th><th>Count</th><th>Pct</th><th></th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </div>"""


def render_finding(idx: int, finding: dict) -> str:
    headline = finding.get("headline", "")
    implication = finding.get("composio_implication", "")
    metrics = finding.get("supporting_metrics", {})

    metrics_html = ""
    for k, v in list(metrics.items())[:4]:
        if isinstance(v, (int, float)):
            metrics_html += f'<div class="metric-chip"><span>{k.replace("_", " ")}</span><strong>{v}</strong></div>'
        elif isinstance(v, dict) and "count" in v:
            metrics_html += f'<div class="metric-chip"><span>{k.replace("_"," ")}</span><strong>{v["count"]} ({v.get("pct",0):.1f}%)</strong></div>'

    return f"""
    <div class="finding-card" data-idx="{idx}">
      <div class="finding-num">#{idx}</div>
      <div class="finding-body">
        <p class="finding-headline">{headline}</p>
        <p class="finding-implication"><span class="implication-label">→ Composio:</span> {implication}</p>
        {f'<div class="metric-chips">{metrics_html}</div>' if metrics_html else ''}
      </div>
    </div>"""


def render_2x2(easy_wins: dict) -> str:
    counts = easy_wins.get("quadrant_counts", {})
    apps_by_q = easy_wins.get("apps_by_quadrant", {})
    methodology = easy_wins.get("methodology", {})

    quadrants = [
        ("Easy Win",        "Low Friction + High Value",  "Build immediately",    "top-right"),
        ("Quick Prototype", "Low Friction + Low Value",   "Fast but limited ROI", "top-left"),
        ("Outreach Target", "High Friction + High Value", "Worth the unlock",     "bottom-right"),
        ("Deprioritize",    "High Friction + Low Value",  "High cost, low ROI",   "bottom-left"),
    ]

    cells = ""
    for label, desc, action, pos in quadrants:
        d = counts.get(label, {})
        count = d.get("count", 0) if isinstance(d, dict) else 0
        pct = d.get("pct", 0.0) if isinstance(d, dict) else 0.0
        color = QUADRANT_COLORS.get(label, "#6366f1")
        apps = apps_by_q.get(label, [])
        app_list = ", ".join(apps[:5]) + (" …" if len(apps) > 5 else "")
        cells += f"""
        <div class="q-cell {pos}" style="border-color:{color}30;background:{color}08">
          <div class="q-label" style="color:{color}">{label}</div>
          <div class="q-count" style="color:{color}">{count} <span>({pct:.0f}%)</span></div>
          <div class="q-desc">{desc}</div>
          <div class="q-action">{action}</div>
          {f'<div class="q-apps">{app_list}</div>' if app_list else ''}
        </div>"""

    x_axis = methodology.get("x_axis", {})
    y_axis = methodology.get("y_axis", {})
    rationale = y_axis.get("rationale", "")

    return f"""
    <div class="two-by-two">
      <div class="axis-label y-axis-label">↑ API Breadth / Value</div>
      <div class="q-grid">{cells}</div>
      <div class="axis-label x-axis-label">→ Friction / Access Difficulty</div>
    </div>
    <div class="methodology-note">
      <strong>2×2 Rule:</strong>
      X-axis: <code>self_serve_status</code> — low-friction values: {", ".join(x_axis.get("low_friction_values", []))}.
      Y-axis: <code>api_breadth</code> — high-value values: {", ".join(y_axis.get("high_value_breadths", []))}.
      <br>{rationale}
    </div>"""


def render_verification(v: dict) -> str:
    if not v.get("available"):
        return f'<p class="empty">{v.get("note", "Verification data unavailable.")}</p>'

    fp = v.get("first_pass_accuracy")
    final = v.get("final_pass_accuracy")
    imp = v.get("improvement")
    sample = v.get("verification_sample_size", "?")

    field_rows = ""
    for field, data in (v.get("field_accuracy") or {}).items():
        acc = data.get("accuracy", 0)
        color = "#22c55e" if acc >= 0.8 else "#f59e0b" if acc >= 0.5 else "#ef4444"
        field_rows += f"""
        <tr>
          <td>{field.replace("_", " ")}</td>
          <td style="color:{color}">{acc*100:.0f}%</td>
          <td>{data.get('matches', 0)}</td>
          <td>{data.get('mismatches', 0)}</td>
        </tr>"""

    error_rows = ""
    for e in (v.get("ranked_error_categories") or []):
        error_rows += f'<tr><td>{e["category"].replace("_"," ")}</td><td class="num">{e["count"]}</td></tr>'

    return f"""
    <div class="verif-grid">
      <div class="verif-stat"><span>First-pass accuracy</span><strong>{f"{fp*100:.1f}%" if fp is not None else "N/A"}</strong></div>
      <div class="verif-stat"><span>Final accuracy</span><strong>{f"{final*100:.1f}%" if final is not None else "N/A"}</strong></div>
      <div class="verif-stat"><span>Improvement</span><strong>{f"+{imp*100:.1f}%" if imp else "—"}</strong></div>
      <div class="verif-stat"><span>Sample size</span><strong>{sample} apps</strong></div>
      <div class="verif-stat"><span>Method</span><strong>{"Automated" if v.get("automated") else "Manual"}</strong></div>
      <div class="verif-stat"><span>Human review done</span><strong>{"Yes" if v.get("human_performed") else "No"}</strong></div>
    </div>
    <div class="verif-tables">
      <div class="table-wrap">
        <table class="dist-table">
          <thead><tr><th>Field</th><th>Accuracy</th><th>Matches</th><th>Mismatches</th></tr></thead>
          <tbody>{field_rows or "<tr><td colspan=4>No field data</td></tr>"}</tbody>
        </table>
      </div>
      {f'''<div class="table-wrap">
        <table class="dist-table">
          <thead><tr><th>Error category</th><th>Count</th></tr></thead>
          <tbody>{error_rows}</tbody>
        </table>
      </div>''' if error_rows else ''}
    </div>
    <p class="verif-note">{v.get("remaining_error_note","")}</p>"""


def build_html(data: dict) -> str:
    meta = data.get("meta", {})
    n = meta.get("total_records_analysed", 0)
    source = meta.get("source_file", "")
    findings = data.get("key_findings", [])
    metrics = data.get("metrics", {})
    verification = data.get("verification", {})
    methodology = data.get("methodology", {})

    auth = metrics.get("authentication", {})
    access = metrics.get("developer_access", {})
    api = metrics.get("api_surface", {})
    mcp_m = metrics.get("mcp", {})
    build_m = metrics.get("buildability", {})
    blockers = metrics.get("blockers", {})
    easy_wins = metrics.get("easy_wins_vs_outreach", {})
    evidence = metrics.get("evidence_quality", {})

    # --- Hero stats ----------------------------------------------------------
    lf = access.get("self_serve_split", {}).get("low_friction", {})
    hero_stats = [
        ("Apps Analysed",    str(n),                                           "",                                           "#6366f1"),
        ("Self-serve",       f'{lf.get("pct", 0):.0f}%',                      f'{lf.get("count",0)} apps',                  "#22c55e"),
        ("Has MCP",          f'{mcp_m.get("mcp_yes_total",{}).get("pct",0):.0f}%',  f'{mcp_m.get("mcp_yes_total",{}).get("count",0)} apps', "#f59e0b"),
        ("Easy Wins",        str(easy_wins.get("quadrant_counts",{}).get("Easy Win",{}).get("count",0)), "Build now",       "#22c55e"),
        ("Blocked",          str(build_m.get("buildability_distribution",{}).get("Blocked",{}).get("count",0)), "Need BD/legal", "#ef4444"),
    ]

    hero_html = "".join(render_stat_card(*s) for s in hero_stats)

    # --- Auth section --------------------------------------------------------
    oauth_pct = auth.get("oauth_prevalence", {}).get("pct", 0)
    apikey_pct = auth.get("api_key_or_token_prevalence", {}).get("pct", 0)
    multi_pct = auth.get("multi_auth_prevalence", {}).get("pct", 0)

    auth_overview = f"""
    <div class="mini-stats">
      <div class="mini-stat"><div class="mini-val" style="color:#6366f1">{oauth_pct:.0f}%</div><div class="mini-label">OAuth</div></div>
      <div class="mini-stat"><div class="mini-val" style="color:#f59e0b">{apikey_pct:.0f}%</div><div class="mini-label">API Key / Token</div></div>
      <div class="mini-stat"><div class="mini-val" style="color:#22c55e">{multi_pct:.0f}%</div><div class="mini-label">Multi-auth</div></div>
      <div class="mini-stat"><div class="mini-val" style="color:#ef4444">{auth.get("unknown_or_other_only",{}).get("pct",0):.0f}%</div><div class="mini-label">Unknown / Other</div></div>
    </div>"""
    auth_table = render_dist_table(
        {k: {"count": v, "pct": v / n * 100 if n else 0} for k, v in list(auth.get("top_raw_methods", {}).items())},
        "Auth method (raw)",
    )

    # --- Access section ------------------------------------------------------
    access_table = render_dist_table(
        access.get("overall_distribution", {}),
        "Self-serve status",
        color_map={
            "Self-serve": "#22c55e",
            "Self-serve w/ restrictions": "#84cc16",
            "Trial": "#06b6d4",
            "Paid plan required": "#f59e0b",
            "Admin approval": "#f97316",
            "Partner approval": "#ef4444",
            "Contact sales": "#dc2626",
            "Unknown": "#64748b",
        },
    )

    # --- API section ---------------------------------------------------------
    api_type_table = render_dist_table(
        api.get("api_type_distribution", {}),
        "API type",
        color_map={"REST": "#6366f1", "GraphQL": "#f59e0b", "SDK": "#22c55e", "CLI": "#06b6d4", "None found": "#64748b"},
    )
    api_breadth_table = render_dist_table(
        api.get("api_breadth_distribution", {}),
        "API breadth",
        color_map={"Very broad": "#22c55e", "Broad": "#84cc16", "Moderate": "#f59e0b", "Narrow": "#ef4444", "Unknown": "#64748b"},
    )

    # --- MCP section ---------------------------------------------------------
    mcp_dist = {
        "Official MCP":              mcp_m.get("mcp_available_distribution", {}).get("official", {}),
        "Third-party / Community":   mcp_m.get("mcp_available_distribution", {}).get("third_party_or_community", {}),
        "No evidence found":         mcp_m.get("mcp_available_distribution", {}).get("no_evidence_found", {}),
        "Unknown":                   mcp_m.get("mcp_available_distribution", {}).get("unknown", {}),
    }
    mcp_table = render_dist_table(
        mcp_dist,
        "MCP availability",
        color_map={
            "Official MCP": "#22c55e",
            "Third-party / Community": "#f59e0b",
            "No evidence found": "#ef4444",
            "Unknown": "#64748b",
        },
    )

    # --- Buildability --------------------------------------------------------
    build_table = render_dist_table(
        build_m.get("buildability_distribution", {}),
        "Buildability verdict",
        color_map=BUILDABILITY_COLORS,
    )

    # --- Blockers ------------------------------------------------------------
    blocker_table = render_dist_table(
        blockers.get("ranked_blockers", {}),
        "Primary blocker",
    )

    # --- Confidence / Evidence -----------------------------------------------
    conf_table = render_dist_table(
        evidence.get("confidence_distribution", {}),
        "Confidence",
        color_map=CONFIDENCE_COLORS,
    )
    evidence_stats = f"""
    <div class="mini-stats">
      <div class="mini-stat"><div class="mini-val" style="color:#22c55e">{evidence.get("pct_with_any_evidence",0):.0f}%</div><div class="mini-label">Any evidence</div></div>
      <div class="mini-stat"><div class="mini-val" style="color:#6366f1">{evidence.get("pct_with_official_docs_evidence",0):.0f}%</div><div class="mini-label">Official docs cited</div></div>
      <div class="mini-stat"><div class="mini-val" style="color:#f59e0b">{evidence.get("requires_human_review",{}).get("count",0)}</div><div class="mini-label">Need human review</div></div>
    </div>"""

    # --- Findings ------------------------------------------------------------
    findings_html = "".join(
        render_finding(i + 1, f) for i, f in enumerate(findings)
    )

    # --- 2×2 -----------------------------------------------------------------
    two_by_two_html = render_2x2(easy_wins)

    # --- Verification --------------------------------------------------------
    verif_html = render_verification(verification)

    # --- Methodology note ----------------------------------------------------
    meth = methodology.get("easy_wins_2x2", {})
    meth_html = "<br>".join(
        f"<code>{k}</code>: {v}"
        for k, v in meth.items()
        if k.startswith("quadrant_")
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Composio Product Ops — Integration Landscape</title>
  <meta name="description" content="Product Ops insights across {n} apps: auth patterns, API surface, MCP readiness, buildability, and easy-win prioritisation for Composio connectors." />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet" />
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

    :root {{
      --bg:       #0a0b0f;
      --surface:  #111318;
      --surface2: #181b22;
      --border:   #1e2330;
      --border2:  #252b3b;
      --text:     #e2e8f0;
      --text2:    #94a3b8;
      --text3:    #64748b;
      --accent:   #6366f1;
      --green:    #22c55e;
      --yellow:   #f59e0b;
      --red:      #ef4444;
      --cyan:     #06b6d4;
      --radius:   12px;
      --radius-sm:8px;
    }}

    html {{ scroll-behavior: smooth; }}
    body {{
      font-family: "Inter", system-ui, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.6;
      min-height: 100vh;
    }}

    /* ── Top nav ── */
    nav {{
      position: sticky; top: 0; z-index: 100;
      background: rgba(10,11,15,0.85);
      backdrop-filter: blur(16px);
      border-bottom: 1px solid var(--border);
      padding: 0 2rem;
      display: flex; align-items: center; justify-content: space-between;
      height: 56px;
    }}
    .nav-brand {{
      font-weight: 700; font-size: 0.95rem; letter-spacing: -0.01em;
      display: flex; align-items: center; gap: 0.5rem;
    }}
    .nav-brand .dot {{ width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }}
    .nav-links {{ display: flex; gap: 1.5rem; }}
    .nav-links a {{
      font-size: 0.8rem; font-weight: 500; color: var(--text2);
      text-decoration: none; transition: color .2s;
    }}
    .nav-links a:hover {{ color: var(--text); }}
    .source-badge {{
      font-size: 0.7rem; font-family: "JetBrains Mono", monospace;
      background: var(--surface2); border: 1px solid var(--border2);
      color: var(--text3); padding: 3px 8px; border-radius: 20px;
    }}

    /* ── Layout ── */
    main {{ max-width: 1280px; margin: 0 auto; padding: 2.5rem 1.5rem 5rem; }}

    /* ── Hero ── */
    .hero {{
      background: linear-gradient(135deg, #0d0f1a 0%, #111827 50%, #0d0f1a 100%);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 3rem 2.5rem 2rem;
      margin-bottom: 2rem;
      position: relative; overflow: hidden;
    }}
    .hero::before {{
      content: "";
      position: absolute; inset: 0;
      background: radial-gradient(ellipse at 20% 50%, #6366f120 0%, transparent 60%),
                  radial-gradient(ellipse at 80% 20%, #22c55e15 0%, transparent 50%);
      pointer-events: none;
    }}
    .hero-title {{
      font-size: 2rem; font-weight: 800; letter-spacing: -0.03em;
      background: linear-gradient(135deg, #e2e8f0, #94a3b8);
      -webkit-background-clip: text; -webkit-text-fill-color: transparent;
      margin-bottom: 0.5rem;
    }}
    .hero-sub {{
      color: var(--text2); font-size: 0.9rem; margin-bottom: 2rem;
    }}
    .hero-stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 1rem; }}

    /* ── Stat cards ── */
    .stat-card {{
      background: var(--surface2); border: 1px solid var(--border2);
      border-radius: var(--radius-sm); padding: 1.1rem 1.2rem;
      transition: border-color .2s, transform .2s;
    }}
    .stat-card:hover {{ border-color: #6366f140; transform: translateY(-2px); }}
    .stat-label {{ font-size: 0.72rem; font-weight: 500; color: var(--text3); text-transform: uppercase; letter-spacing: 0.06em; margin-bottom: 0.35rem; }}
    .stat-value {{ font-size: 1.7rem; font-weight: 700; letter-spacing: -0.03em; line-height: 1; }}
    .stat-sub {{ font-size: 0.75rem; color: var(--text3); margin-top: 0.2rem; }}

    /* ── Sections ── */
    section {{ margin-bottom: 2.5rem; }}
    .section-header {{
      display: flex; align-items: center; gap: 0.75rem;
      margin-bottom: 1.25rem; padding-bottom: 0.75rem;
      border-bottom: 1px solid var(--border);
    }}
    .section-num {{
      width: 26px; height: 26px; border-radius: 6px;
      background: var(--accent); color: #fff;
      font-size: 0.7rem; font-weight: 700;
      display: flex; align-items: center; justify-content: center;
    }}
    .section-title {{ font-size: 1rem; font-weight: 700; }}

    .card {{
      background: var(--surface); border: 1px solid var(--border);
      border-radius: var(--radius); padding: 1.5rem;
    }}
    .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }}
    @media (max-width: 700px) {{ .grid-2 {{ grid-template-columns: 1fr; }} }}

    /* ── Mini stats row ── */
    .mini-stats {{
      display: flex; gap: 1rem; flex-wrap: wrap; margin-bottom: 1.25rem;
    }}
    .mini-stat {{
      background: var(--surface2); border: 1px solid var(--border2);
      border-radius: var(--radius-sm); padding: 0.75rem 1rem;
      min-width: 90px; text-align: center;
    }}
    .mini-val {{ font-size: 1.3rem; font-weight: 700; letter-spacing: -0.02em; }}
    .mini-label {{ font-size: 0.7rem; color: var(--text3); margin-top: 2px; }}

    /* ── Bar table ── */
    .table-wrap {{ overflow-x: auto; }}
    .dist-table {{
      width: 100%; border-collapse: collapse; font-size: 0.82rem;
    }}
    .dist-table th {{
      text-align: left; padding: 0.5rem 0.75rem;
      color: var(--text3); font-weight: 600; font-size: 0.72rem;
      text-transform: uppercase; letter-spacing: 0.05em;
      border-bottom: 1px solid var(--border);
    }}
    .dist-table td {{ padding: 0.45rem 0.75rem; border-bottom: 1px solid var(--border); }}
    .dist-table tr:last-child td {{ border-bottom: none; }}
    .dist-table tr:hover td {{ background: var(--surface2); }}
    .num {{ text-align: right; font-family: "JetBrains Mono", monospace; font-size: 0.78rem; }}
    .bar-cell {{ width: 120px; }}
    .bar-track {{ width: 100%; height: 5px; background: var(--border2); border-radius: 3px; overflow: hidden; }}
    .bar-fill {{ height: 100%; border-radius: 3px; transition: width 0.6s ease; }}
    .dot {{ display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 6px; }}

    /* ── Findings ── */
    .finding-card {{
      display: flex; gap: 1.25rem;
      background: var(--surface); border: 1px solid var(--border);
      border-radius: var(--radius); padding: 1.25rem 1.5rem;
      margin-bottom: 1rem;
      transition: border-color .2s, transform .2s;
    }}
    .finding-card:hover {{ border-color: #6366f140; transform: translateX(3px); }}
    .finding-num {{
      width: 28px; height: 28px; border-radius: 50%; flex-shrink: 0;
      background: linear-gradient(135deg, #6366f1, #818cf8);
      font-size: 0.72rem; font-weight: 700; color: #fff;
      display: flex; align-items: center; justify-content: center;
    }}
    .finding-headline {{
      font-weight: 600; font-size: 0.9rem; line-height: 1.5;
      margin-bottom: 0.5rem; color: var(--text);
    }}
    .finding-implication {{
      font-size: 0.82rem; color: var(--text2); line-height: 1.6;
    }}
    .implication-label {{
      font-weight: 600; color: var(--accent);
    }}
    .metric-chips {{
      display: flex; flex-wrap: wrap; gap: 0.4rem; margin-top: 0.75rem;
    }}
    .metric-chip {{
      font-size: 0.7rem; background: var(--surface2); border: 1px solid var(--border2);
      border-radius: 20px; padding: 3px 10px; color: var(--text2);
      display: flex; gap: 5px; align-items: center;
    }}
    .metric-chip strong {{ color: var(--text); }}

    /* ── 2×2 ── */
    .two-by-two {{ position: relative; margin-bottom: 1rem; }}
    .axis-label {{
      font-size: 0.72rem; font-weight: 600; color: var(--text3);
      text-transform: uppercase; letter-spacing: 0.08em;
    }}
    .y-axis-label {{
      writing-mode: vertical-rl; transform: rotate(180deg);
      position: absolute; left: -1.5rem; top: 50%; translate: 0 -50%;
    }}
    .x-axis-label {{ text-align: center; margin-top: 0.5rem; }}
    .q-grid {{
      display: grid; grid-template-columns: 1fr 1fr;
      grid-template-rows: 1fr 1fr; gap: 0.75rem;
      min-height: 320px;
    }}
    .q-cell {{
      border: 1px solid; border-radius: var(--radius);
      padding: 1.25rem; display: flex; flex-direction: column; gap: 0.3rem;
    }}
    .top-right {{ order: 2; }}
    .top-left  {{ order: 1; }}
    .bottom-right {{ order: 4; }}
    .bottom-left  {{ order: 3; }}
    .q-label {{ font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; }}
    .q-count {{ font-size: 1.6rem; font-weight: 800; letter-spacing: -0.03em; }}
    .q-count span {{ font-size: 0.8rem; font-weight: 500; opacity: 0.7; }}
    .q-desc {{ font-size: 0.77rem; color: var(--text2); }}
    .q-action {{ font-size: 0.72rem; color: var(--text3); font-style: italic; }}
    .q-apps {{
      font-size: 0.68rem; color: var(--text3); margin-top: auto;
      font-family: "JetBrains Mono", monospace;
      border-top: 1px solid var(--border); padding-top: 0.4rem;
    }}
    .methodology-note {{
      font-size: 0.77rem; color: var(--text3); line-height: 1.7;
      background: var(--surface2); border: 1px solid var(--border2);
      border-radius: var(--radius-sm); padding: 0.9rem 1rem;
      margin-top: 0.75rem;
    }}
    .methodology-note code {{
      font-family: "JetBrains Mono", monospace; font-size: 0.72rem;
      background: var(--border); padding: 1px 5px; border-radius: 3px;
    }}

    /* ── Verification ── */
    .verif-grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(140px,1fr));
      gap: 0.75rem; margin-bottom: 1.25rem;
    }}
    .verif-stat {{
      background: var(--surface2); border: 1px solid var(--border2);
      border-radius: var(--radius-sm); padding: 0.75rem 1rem;
    }}
    .verif-stat span {{ display: block; font-size: 0.7rem; color: var(--text3); margin-bottom: 3px; }}
    .verif-stat strong {{ font-size: 1rem; font-weight: 700; }}
    .verif-tables {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }}
    @media (max-width: 700px) {{ .verif-tables {{ grid-template-columns: 1fr; }} }}
    .verif-note {{
      font-size: 0.78rem; color: var(--text3); margin-top: 1rem;
      border-left: 2px solid var(--accent); padding-left: 0.75rem;
    }}

    /* ── Misc ── */
    .empty {{ color: var(--text3); font-size: 0.82rem; padding: 0.75rem 0; }}
    .badge {{
      display: inline-block; font-size: 0.65rem; font-weight: 600;
      padding: 2px 8px; border-radius: 20px; margin-right: 4px;
    }}
    footer {{
      border-top: 1px solid var(--border);
      padding: 1.5rem; text-align: center;
      font-size: 0.75rem; color: var(--text3);
    }}
  </style>
</head>
<body>

<nav>
  <div class="nav-brand"><div class="dot"></div> Composio Product Ops</div>
  <div class="nav-links">
    <a href="#findings">Findings</a>
    <a href="#auth">Auth</a>
    <a href="#access">Access</a>
    <a href="#api">API Surface</a>
    <a href="#mcp">MCP</a>
    <a href="#buildability">Buildability</a>
    <a href="#easy-wins">Easy Wins</a>
    <a href="#verification">Verification</a>
  </div>
  <span class="source-badge">n={n} · {source.split(" ")[0]}</span>
</nav>

<main>

  <!-- Hero -->
  <div class="hero">
    <h1 class="hero-title">Integration Landscape Analysis</h1>
    <p class="hero-sub">Product Ops intelligence across {n} apps · Source: <code style="font-size:0.78rem;font-family:'JetBrains Mono',monospace">{source}</code></p>
    <div class="hero-stats">{hero_html}</div>
  </div>

  <!-- Key Findings -->
  <section id="findings">
    <div class="section-header">
      <div class="section-num">★</div>
      <span class="section-title">Key Findings</span>
    </div>
    {findings_html if findings_html else '<p class="empty">No findings computed.</p>'}
  </section>

  <!-- Authentication -->
  <section id="auth">
    <div class="section-header">
      <div class="section-num">1</div>
      <span class="section-title">Authentication</span>
    </div>
    <div class="card">
      {auth_overview}
      {auth_table}
    </div>
  </section>

  <!-- Developer Access -->
  <section id="access">
    <div class="section-header">
      <div class="section-num">2</div>
      <span class="section-title">Developer Access</span>
    </div>
    <div class="card">
      <div class="mini-stats">
        <div class="mini-stat"><div class="mini-val" style="color:var(--green)">{lf.get("pct",0):.0f}%</div><div class="mini-label">Low friction</div></div>
        <div class="mini-stat"><div class="mini-val" style="color:var(--red)">{access.get("self_serve_split",{}).get("gated",{}).get("pct",0):.0f}%</div><div class="mini-label">Gated</div></div>
        <div class="mini-stat"><div class="mini-val" style="color:var(--yellow)">{access.get("paid_plan_required",{}).get("count",0)}</div><div class="mini-label">Paid plan</div></div>
        <div class="mini-stat"><div class="mini-val" style="color:var(--yellow)">{access.get("admin_approval",{}).get("count",0)}</div><div class="mini-label">Admin approval</div></div>
        <div class="mini-stat"><div class="mini-val" style="color:var(--red)">{access.get("partner_or_contact_sales",{}).get("count",0)}</div><div class="mini-label">Partner / Sales</div></div>
      </div>
      {access_table}
    </div>
  </section>

  <!-- API Surface -->
  <section id="api">
    <div class="section-header">
      <div class="section-num">3</div>
      <span class="section-title">API Surface</span>
    </div>
    <div class="grid-2">
      <div class="card">{api_type_table}</div>
      <div class="card">{api_breadth_table}</div>
    </div>
  </section>

  <!-- MCP -->
  <section id="mcp">
    <div class="section-header">
      <div class="section-num">4</div>
      <span class="section-title">MCP Readiness</span>
    </div>
    <div class="card">
      <div class="mini-stats">
        <div class="mini-stat"><div class="mini-val" style="color:var(--green)">{mcp_m.get("mcp_available_distribution",{}).get("official",{}).get("count",0)}</div><div class="mini-label">Official MCP</div></div>
        <div class="mini-stat"><div class="mini-val" style="color:var(--yellow)">{mcp_m.get("mcp_available_distribution",{}).get("third_party_or_community",{}).get("count",0)}</div><div class="mini-label">3rd-party / community</div></div>
        <div class="mini-stat"><div class="mini-val" style="color:var(--red)">{mcp_m.get("mcp_available_distribution",{}).get("no_evidence_found",{}).get("count",0)}</div><div class="mini-label">No evidence</div></div>
        <div class="mini-stat"><div class="mini-val" style="color:var(--text3)">{mcp_m.get("mcp_available_distribution",{}).get("unknown",{}).get("count",0)}</div><div class="mini-label">Unknown</div></div>
      </div>
      {mcp_table}
    </div>
  </section>

  <!-- Buildability -->
  <section id="buildability">
    <div class="section-header">
      <div class="section-num">5</div>
      <span class="section-title">Buildability &amp; Blockers</span>
    </div>
    <div class="grid-2">
      <div class="card">{build_table}</div>
      <div class="card">
        {blocker_table if blockers.get("ranked_blockers") else '<p class="empty">No primary blockers recorded.</p>'}
      </div>
    </div>
  </section>

  <!-- Easy Wins 2×2 -->
  <section id="easy-wins">
    <div class="section-header">
      <div class="section-num">6</div>
      <span class="section-title">Easy Wins vs Outreach — 2×2</span>
    </div>
    <div class="card">
      {two_by_two_html}
    </div>
  </section>

  <!-- Evidence Quality -->
  <section id="evidence">
    <div class="section-header">
      <div class="section-num">7</div>
      <span class="section-title">Evidence &amp; Confidence</span>
    </div>
    <div class="card">
      {evidence_stats}
      {conf_table}
    </div>
  </section>

  <!-- Verification -->
  <section id="verification">
    <div class="section-header">
      <div class="section-num">8</div>
      <span class="section-title">Verification Summary</span>
    </div>
    <div class="card">
      {verif_html}
    </div>
  </section>

</main>

<footer>
  Composio Product Ops · {n} apps analysed · Dashboard auto-generated from <code>data/analysis.json</code>
</footer>

</body>
</html>"""


def main() -> None:
    data = load_analysis()
    html = build_html(data)
    OUTPUT_PATH.write_text(html, encoding="utf-8")
    n = data.get("meta", {}).get("total_records_analysed", "?")
    print(f"✓ Written {OUTPUT_PATH}  ({n} records)")


if __name__ == "__main__":
    main()
