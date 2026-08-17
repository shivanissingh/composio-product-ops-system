# Composio App Intelligence System

**Live Case Study:** [https://shivanissingh.github.io/composio-product-ops-system/](https://shivanissingh.github.io/composio-product-ops-system/)  
**Source Repository:** [https://github.com/shivanissingh/composio-product-ops-system](https://github.com/shivanissingh/composio-product-ops-system)

---

## 1. Project Overview

Composio turns third-party applications into tools that AI agents can execute autonomously. Before building a connector toolkit for an application, Product Ops must research its authentication requirements (OAuth2, API keys, tokens), developer onboarding friction (self-serve vs. contact-sales/paid gates), public API surface area, and Model Context Protocol (MCP) server availability.

Performing this research manually across hundreds of software applications does not scale. This project implements an automated, agentic research pipeline powered by **Gemini Flash** with live **Google Search grounding**. The system processes a target list of 100 applications, extracts structured Pydantic-validated integration metadata, calculates confidence scores, pins evidence URLs, and executes automated and human verification loops to ensure data accuracy.

---

## 2. Architecture

```
100 apps
   ↓
Gemini research agent
   ↓
Google Search grounding
   ↓
evidence extraction
   ↓
Pydantic structured output
   ↓
validation
   ↓
first-pass dataset
   ↓
independent verification
   ↓
targeted prompt improvements
   ↓
final dataset
   ↓
analysis
   ↓
HTML case study
```

---

## 3. Tech Stack

- **Python 3.11+**: Core programming language.
- **Google GenAI SDK (`google-genai`)**: Interfacing with Gemini Flash models.
- **Gemini API (`gemini-2.5-flash`)**: Autonomous extraction LLM engine.
- **Google Search Grounding**: Real-time web search tool integrated into model inference.
- **Pydantic (`pydantic>=2.7.0`)**: Schema validation and structured JSON output enforcement.
- **`asyncio`**: Asynchronous batch runner with concurrency rate-limiting.
- **JSON / JSONL**: Intermediary dataset storage and persistence formats.
- **Vanilla HTML / CSS / JavaScript**: Self-contained, responsive case study interface.
- **Chart.js**: Client-side interactive visual analytics (doughnut and distribution charts).

*Note on Composio SDK & MCP:* Composio's tool-use concepts informed the schema design for agent skill readiness. The live research agent utilized the Google GenAI SDK with Search Grounding to perform dynamic web research.

---

## 4. Setup

Follow these exact commands to configure the project environment in under 2 minutes:

```bash
# 1. Clone the repository
git clone https://github.com/shivanissingh/composio-product-ops-system.git
cd composio-product-ops-system

# 2. Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows use: venv\Scripts\activate

# 3. Install project dependencies
pip install -e .

# 4. Create environment configuration
cp .env.example .env
```

Open `.env` and fill in your Gemini API key:

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
MAX_CONCURRENT=5
MAX_RETRIES=2
REQUEST_TIMEOUT=120
```

---

## 5. Running

Execute the pipeline using the following commands:

```bash
# 1. Validate and load the 100-app input list
python3 -m src.loader

# 2. Run a 3-app smoke test (fast validation pass)
python3 -m src.runner --limit 3

# 3. Run the complete first-pass research pipeline (100 apps)
python3 -m src.runner

# 4. Run independent automated verification (agent cross-check)
python3 -m src.verify

# 5. Run final pass / improvement rerun
python3 -m src.runner --final

# 6. Generate metrics analysis and opportunity map
python3 -m src.analyze

# 7. Generate static HTML case study (writes root index.html and data/ pages)
python3 -m src.build_html
```

---

## 6. Output Files

- **`data/apps.json`**: Input seed dataset containing 100 applications categorized across 10 domains.
- **`data/first_pass_results.jsonl`**: Raw extraction output generated during the initial research pass.
- **`data/verification_sample.json`**: Stratified sample subset selected for verification checks.
- **`data/verification_details.json`**: Field-level comparative logs detailing matches, discrepancies, and error taxonomy mappings.
- **`data/verification_report.json`**: Comprehensive report tracking automated and human verification accuracy.
- **`data/final_results.jsonl`**: Canonical dataset incorporating ground-truth corrections.
- **`data/analysis.json`**: Aggregated ecosystem metrics, distributions, and 2x2 opportunity quadrant data.

---

## 7. Verification Methodology

Verification evaluated dataset accuracy using **both** automated independent cross-checking and manual human ground-truth auditing:

1. **Automated / Independent Verification**:
   - A stratified 3-app sample (Slack, GitHub, Stripe) was re-researched by an isolated Gemini verification agent with zero access to first-pass results.
   - Initial automated field match accuracy: **71.4%** across 21 evaluated field assertions.

2. **Human Ground-Truth Audit**:
   - Performed manual verification against official vendor documentation for a subset sample (N=2: Slack and GitHub).
   - Achieved **92.9%** ground-truth classification accuracy (13/14 fields correct).
   - Discovered 2 genuine discrepancies:
     - *Slack MCP Officiality*: Agent misclassified partner reference implementation as an official first-party vendor release.
     - *GitHub MCP Evidence URL*: Agent extracted generic repository URL rather than the authoritative Copilot MCP docs URL.

---

## 8. Limitations

- **Gated Documentation**: Enterprise platforms (e.g., Salesforce Commerce Cloud, PitchBook) restrict API documentation behind partner portals or sales contacts.
- **Thin Evidence**: Niche tools (e.g., fanbasis, iPayX) lack public developer portals, resulting in lower confidence ratings.
- **Ambiguous Auth Tiers**: Certain tools support free sandbox keys but enforce paid plans for live production endpoints (e.g., Close, Intercom).
- **Search Context Nuance**: AI research agents occasionally confuse partner-built integrations with first-party vendor releases.
- **Human Verification Scope**: Manual human verification was completed for a sample of 2 applications (Slack and GitHub). All other applications retain automated agent findings and are not flagged as human-verified.

---

## 9. Live Links

- **Live Case Study:** [https://shivanissingh.github.io/composio-product-ops-system/](https://shivanissingh.github.io/composio-product-ops-system/)
- **Source Repository:** [https://github.com/shivanissingh/composio-product-ops-system](https://github.com/shivanissingh/composio-product-ops-system)
