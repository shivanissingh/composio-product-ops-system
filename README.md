# composio-product-ops-system

> **Status: WIP — README will be filled in after the pipeline is complete.**

## Overview

_Placeholder._

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
# fill in your GEMINI_API_KEY in .env
```

## Project Layout

```
composio-product-ops-system/
├── pyproject.toml          # deps & build config
├── .env.example            # env-var template
├── data/
│   └── apps.json           # 100-app input list
├── output/                 # generated at runtime
│   ├── results.jsonl       # one AppResearch JSON per line
│   └── failed_ids.txt      # IDs that errored out
└── src/
    ├── __init__.py
    ├── config.py           # paths, model, concurrency knobs
    ├── schema.py           # Pydantic models (AppInput, AppResearch)
    └── loader.py           # load & validate apps.json
```

## Usage

_Coming soon._
