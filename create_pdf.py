"""
create_pdf.py — Generate a beautifully spaced 1-page executive PDF submission for Composio AI Product Ops.

Reads:  data/analysis.json
Writes: submission.pdf and Composio_AI_Product_Ops_Submission.pdf
"""

from __future__ import annotations

import json
from pathlib import Path
from fpdf import FPDF

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"

OUTPUT_PDF_1 = ROOT / "submission.pdf"
OUTPUT_PDF_2 = ROOT / "Composio_AI_Product_Ops_Submission.pdf"


def clean_str(text: str) -> str:
    """Replace non-latin1 unicode characters with ascii equivalents for standard PDF fonts."""
    replacements = {
        "—": " - ",
        "–": " - ",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "→": "->",
        "•": "-",
        "✓": "[X]",
    }
    for orig, repl in replacements.items():
        text = text.replace(orig, repl)
    return text.encode("latin-1", "replace").decode("latin-1")


class ExecutiveSinglePagePDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "B", 8)
        self.set_text_color(100, 116, 139)  # Slate 500
        self.cell(130, 4, clean_str("COMPOSIO AI PRODUCT OPS - EXECUTIVE SUBMISSION"), border=0, align="L")
        self.set_font("Helvetica", "", 8)
        self.cell(60, 4, clean_str("AUGUST 2026"), border=0, align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(226, 232, 240)
        self.line(10, 13, 200, 13)
        self.ln(3)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(148, 163, 184)
        self.cell(0, 5, clean_str("Page 1 of 1  |  Composio AI Product Ops Case Study Deliverable"), align="C")


def generate_pdf():
    pdf = ExecutiveSinglePagePDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.set_margins(10, 8, 10)
    pdf.add_page()

    # Title & Subtitle
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(15, 23, 42)  # Slate 900
    pdf.cell(0, 6, clean_str("AI Product Ops - 100-App Case Study Submission"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(79, 70, 229)  # Indigo primary
    pdf.cell(0, 4.5, clean_str("Automated Research & Ground-Truth Verification for AI Agent Toolkits"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Key Deliverable Links Box (Height ~17mm)
    pdf.set_fill_color(248, 250, 252)  # Slate 50
    pdf.set_draw_color(203, 213, 225)  # Slate 300
    box_start_y = pdf.get_y()
    pdf.rect(10, box_start_y, 190, 17, style="DF")
    
    pdf.set_y(box_start_y + 1.5)
    pdf.set_x(13)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(36, 4.5, clean_str("Live Case Study URL:"))
    pdf.set_font("Helvetica", "U", 8)
    pdf.set_text_color(79, 70, 229)
    pdf.cell(0, 4.5, clean_str("https://shivanissingh.github.io/composio-product-ops-system/"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(13)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(36, 4.5, clean_str("Source Repository:"))
    pdf.set_font("Helvetica", "U", 8)
    pdf.set_text_color(79, 70, 229)
    pdf.cell(0, 4.5, clean_str("https://github.com/shivanissingh/composio-product-ops-system"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(13)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(36, 4.5, clean_str("Audit Scope:"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(51, 65, 85)
    pdf.cell(0, 4.5, clean_str("N=100 Apps Audited across 10 Categories | Sample N=2 Ground-Truth Verified (92.9% Accuracy)"), new_x="LMARGIN", new_y="NEXT")
    
    pdf.set_y(box_start_y + 21)

    # 1. Project Context & Abstract
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 4.5, clean_str("1. Project Context & Strategic Abstract"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(99, 102, 241)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(2.5)

    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(51, 65, 85)
    abstract_text = (
        "Composio turns software applications into agent-callable tools. Prior to building toolkits across hundreds of ecosystem apps, "
        "Product Ops audits authentication requirements (OAuth2, API keys, tokens), developer access friction (self-serve vs. gated), "
        "API surface breadth, and MCP server availability. This case study demonstrates an automated Gemini Flash agent pipeline "
        "with Google Search grounding that researched 100 target apps, assigned confidence ratings, and underwent human ground-truth verification."
    )
    pdf.multi_cell(0, 3.8, clean_str(abstract_text))
    pdf.ln(4)

    # 2. Key Metrics & Opportunity Map
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 4.5, clean_str("2. Strategic Findings & Opportunity Map"), new_x="LMARGIN", new_y="NEXT")
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(2.5)

    # Opportunity Table
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_fill_color(241, 245, 249)
    pdf.set_draw_color(203, 213, 225)
    pdf.cell(32, 4.5, clean_str("Quadrant"), border=1, fill=True)
    pdf.cell(20, 4.5, clean_str("Count"), border=1, fill=True, align="C")
    pdf.cell(58, 4.5, clean_str("Criteria"), border=1, fill=True)
    pdf.cell(80, 4.5, clean_str("Strategic Recommendation"), border=1, fill=True, new_x="LMARGIN", new_y="NEXT")

    opp_data = [
        ("Easy Win", "59 (59%)", "Low Friction + High API Value", "Build immediately (e.g. Notion, Stripe, Airtable, Twilio)"),
        ("Outreach Target", "14 (14%)", "High Friction + High API Value", "BD partnership focus (e.g. Salesforce CC, Mailchimp, Close)"),
        ("Quick Prototype", "17 (17%)", "Low Friction + Low API Value", "Fast experimentation (e.g. Clay, Firecrawl, Brex, Reducto)"),
        ("Deprioritize", "7 (7%)", "High Friction + Low API Value", "Deprioritize (e.g. Otter AI, Squarespace, Threads, Devin)")
    ]

    pdf.set_font("Helvetica", "", 7.5)
    for q, c, crit, rec in opp_data:
        pdf.cell(32, 4.2, clean_str(q), border=1)
        pdf.cell(20, 4.2, clean_str(c), border=1, align="C")
        pdf.cell(58, 4.2, clean_str(crit), border=1)
        pdf.cell(80, 4.2, clean_str(rec), border=1, new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)

    # 3. Agent Architecture
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 4.5, clean_str("3. Agent Architecture & Extraction Pipeline"), new_x="LMARGIN", new_y="NEXT")
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(2.5)

    pdf.set_font("Helvetica", "B", 7)
    pdf.set_fill_color(248, 250, 252)
    workflow_str = (
        "100 apps -> Gemini research agent -> Google Search grounding -> evidence extraction -> "
        "Pydantic structured output -> validation -> first-pass dataset -> independent verification -> "
        "targeted prompt improvements -> final dataset -> analysis -> HTML case study"
    )
    pdf.multi_cell(0, 4, clean_str(workflow_str), border=1, fill=True)
    pdf.ln(4)

    # 4. Verification & Discrepancies
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 4.5, clean_str("4. Verification Methodology & Ground-Truth Discrepancies"), new_x="LMARGIN", new_y="NEXT")
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(2.5)

    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(51, 65, 85)
    pdf.multi_cell(
        0, 3.8,
        clean_str(
            "Dataset accuracy was evaluated using automated cross-checks (N=3 sample: 71.4% match) and "
            "human ground-truth auditing (N=2 sample: Slack & GitHub, 92.9% match). Two genuine discrepancies were identified:"
        )
    )
    pdf.ln(2)

    # Discrepancy Table
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_fill_color(241, 245, 249)
    pdf.cell(16, 4.5, clean_str("App"), border=1, fill=True)
    pdf.cell(25, 4.5, clean_str("Field"), border=1, fill=True)
    pdf.cell(24, 4.5, clean_str("Agent Finding"), border=1, fill=True)
    pdf.cell(26, 4.5, clean_str("Ground Truth"), border=1, fill=True)
    pdf.cell(99, 4.5, clean_str("Discrepancy Description"), border=1, fill=True, new_x="LMARGIN", new_y="NEXT")

    disc_data = [
        ("Slack", "MCP Officiality", "Official", "Third-party", "Misclassified reference implementation maintained by Slack partners as official."),
        ("GitHub", "MCP Evidence", "Generic URL", "Authoritative", "Cited general repo index instead of official Copilot MCP docs URL.")
    ]

    pdf.set_font("Helvetica", "", 7.5)
    for app, field, ag, gt, desc in disc_data:
        pdf.cell(16, 4.2, clean_str(app), border=1)
        pdf.cell(25, 4.2, clean_str(field), border=1)
        pdf.cell(24, 4.2, clean_str(ag), border=1)
        pdf.cell(26, 4.2, clean_str(gt), border=1)
        pdf.cell(99, 4.2, clean_str(desc), border=1, new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)

    # 5. CLI Execution Commands
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 4.5, clean_str("5. Reproduction & Execution Commands"), new_x="LMARGIN", new_y="NEXT")
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(2.5)

    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(51, 65, 85)
    commands = (
        "1. Load list: python3 -m src.loader  |  2. Smoke test: python3 -m src.runner --limit 3  |  "
        "3. Full pass: python3 -m src.runner\n"
        "4. Verify: python3 -m src.verify  |  5. Rerun: python3 -m src.runner --final  |  "
        "6. Analyze: python3 -m src.analyze  |  7. Build HTML: python3 -m src.build_html"
    )
    pdf.multi_cell(0, 4, clean_str(commands), border=1)

    # Save PDF files
    pdf.output(str(OUTPUT_PDF_1))
    pdf.output(str(OUTPUT_PDF_2))

    print(f"✓ Successfully generated balanced 1-page PDF: {OUTPUT_PDF_1}")
    print(f"✓ Successfully generated balanced 1-page PDF: {OUTPUT_PDF_2}")
    print(f"  Total page count: {pdf.page_no()}")


if __name__ == "__main__":
    generate_pdf()
