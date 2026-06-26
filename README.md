# GEO/SEO OS

A generic, reusable **GEO/SEO Operating System** to maximize visibility in both organic search and AI-powered engines (Google AI Mode, Gemini, Perplexity, OpenAI Search). Apply it to any brand, market, or vertical with a single config file.

## What is this?

This OS treats **SEO** (Search Engine Optimization) and **GEO** (Generative Engine Optimization) as a unified system. It helps you:

- Discover which keywords and intents matter for your brand
- Track whether AI engines cite you or your competitors
- Plan and execute GEO queries across 5 LLM providers
- Audit your site's technical SEO
- Analyze competitor sitemaps and content
- Score opportunities with a unified SEO+GEO algorithm
- Manage costs with approval gates before any paid API call

Everything runs **offline by default**. Paid API calls require explicit approval.

## Quick Start

### 1. Clone and configure

```bash
git clone https://github.com/fjcv2020/geo-seo-os.git
cd geo-seo-os
cp project.config.example project.config
```

Edit `project.config` with your brand:

```
brand: Acme Corp
brand_domain: acme.com
market: US
language_code: en
language_label: English
vertical: project management software
```

### 2. Run governance checks

```bash
python3 tools/geo_seo_os.py test
```

### 3. Generate GEO prompts automatically

```bash
python3 tools/geo_seo_os.py score panel-generate
```

### 4. Plan provider queries (offline, free)

```bash
python3 tools/geo_seo_os.py providers perplexity --dry-run
python3 tools/geo_seo_os.py providers openai_search --dry-run
```

### 5. Audit your site's SEO

```bash
python3 tools/geo_seo_os.py seo audit --url https://your-site.com
```

### 6. (Optional) Run paid API smoke test

Copy `.env.example` to `.env`, fill in your API keys, then:

```bash
python3 tools/geo_seo_os.py costs status           # check estimated costs
python3 workflows/paid_provider_smoke.py --dry-run  # preview
python3 workflows/paid_provider_smoke.py --yes-paid  # execute (~$0.02)
```

## What's Included

### Core Python Package (`src/geo_seo_os/`)

| Module | What it does |
|---|---|
| `cli.py` | Full CLI: governance checks + 10 route groups |
| `config.py` + `project_meta.py` | Settings, paths, brand config loader |
| `geo/cost_guard.py` | Offline cost estimation + approval gate for paid APIs |
| `geo/schema.py` | Brand-agnostic result schema (works for any domain) |
| `geo/providers/` | 5 LLM providers: OpenAI, Perplexity, Gemini, DataForSEO SERP + AI Mode |
| `geo/panel_generator.py` | Auto-generates GEO prompts from keywords + vertical config |
| `geo/sandbox/` | GEO sandbox with full v2 scoring (intent, citation, placeholder detection) |
| `geo/sandbox/signals.py` | Configurable signal system for any vertical/market |
| `seo/keyword_universe.py` | Keyword classification, opportunity scoring, cluster aggregation |
| `seo/keyword_classifier.py` | Configurable keyword-to-cluster classifier |
| `seo/opportunity.py` | Unified SEO+GEO opportunity scoring with recommended actions |
| `seo/serp.py` | DataForSEO SERP payload builder + result parser |
| `seo/audit.py` | Technical SEO auditor (title, meta, H1, schema, canonical, OG, viewport) |
| `competitors/sitemap.py` | Competitor sitemap parser, page-type detection, monthly review |
| `governance/approvals.py` | Approval pack builder + verification |
| `governance/data_catalog.py` | Data catalog discovery + schema validation |
| `reporting/` | Weekly reports, dashboards, evidence manifests |

### Google API Connectors (`workflows/ingest/`)

| Connector | What it does |
|---|---|
| `collect_search_console.py` | Fetch GSC search analytics (clicks, impressions, CTR, position) via OAuth |
| `collect_ga4.py` | Fetch GA4 Data API (page-acquisition, events presets) via OAuth |

Install dependencies: `pip install -r requirements-google-apis.txt`

### Workflows

| Workflow | Mode | Description |
|---|---|---|
| `daily_governance_health.py` | Offline | Runs all governance checks |
| `weekly_seo_geo_plan.py` | Offline | Builds weekly plan from local data |
| `paid_provider_smoke.py` | Paid | Real API calls to 4 providers (~$0.02 per run) |

### Professional Prompts (`prompts/`)

8 prompts for processing GEO/SEO data with AI agents:

- `geo-result-normalizer.md` - Structure raw LLM responses into GEO visibility data
- `content-brief-generator.md` - Generate content briefs from scored opportunities
- `opportunity-scorer.md` - Prioritize opportunities from pain points
- `competitor-page-analyzer.md` - Score competitor pages for GEO citability
- `review-classifier.md` - Classify competitor reviews into pain points
- `ads-angle-generator.md` - Generate ad concepts from opportunities
- `product-insight-generator.md` - Translate pain points into product features
- `monthly-intelligence-report.md` - Synthesize everything into a monthly report

### Operational Wiki (`docs/wiki/`)

17 pages covering strategy, keywords, competitors, content plan, web priorities, legal claims, monitoring, and runbooks. All pages use frontmatter governance.

### Specialized Agents (`.factory/droids/`)

4 droids for [Factory](https://factory.ai):
- `seo-geo-operator` - Daily operator
- `geo-analyst` - GEO visibility specialist
- `content-strategist` - Content pipeline
- `compliance-reviewer` - Claim safety gate

## CLI Reference

### Governance Checks

```bash
python3 tools/geo_seo_os.py wiki-check       # verify wiki pages + frontmatter
python3 tools/geo_seo_os.py claim-check      # scan for forbidden claims
python3 tools/geo_seo_os.py source-check     # verify data schemas
python3 tools/geo_seo_os.py freshness-check  # check review dates
python3 tools/geo_seo_os.py secret-scan      # scan for leaked secrets
python3 tools/geo_seo_os.py test             # run all checks above
```

### Route Groups

```bash
python3 tools/geo_seo_os.py init                              # show project config
python3 tools/geo_seo_os.py costs status                      # cost guard status
python3 tools/geo_seo_os.py costs estimate --openai-search 50 # estimate costs
python3 tools/geo_seo_os.py approvals build --date YYYY-MM-DD # generate approval pack
python3 tools/geo_seo_os.py approvals verify --approval-file PATH
python3 tools/geo_seo_os.py providers perplexity --dry-run    # plan GEO queries
python3 tools/geo_seo_os.py score panel-generate              # auto-generate GEO prompts
python3 tools/geo_seo_os.py score panel-generate --write-data # write to CSV
python3 tools/geo_seo_os.py seo audit --url https://site.com # technical SEO audit
python3 tools/geo_seo_os.py seo audit --html-file page.html   # audit local file
python3 tools/geo_seo_os.py dashboard build --write --date YYYY-MM-DD
python3 tools/geo_seo_os.py reports weekly --report --date YYYY-MM-DD
python3 tools/geo_seo_os.py data catalog                      # generate data catalog
python3 tools/geo_seo_os.py evidence manifest --workflow NAME --run-id ID
```

## GEO Providers

| Provider | Key | Cost/req | What it measures |
|---|---|---|---|
| OpenAI Search | `openai_search` | $0.01 | ChatGPT web search citations |
| Perplexity | `perplexity` | $0.001 | Perplexity answer citations |
| Gemini Grounding | `gemini` | $0.00 | Gemini grounding citations |
| DataForSEO SERP | `dataforseo_serp` | $0.0006 | Google organic SERP positions |
| DataForSEO AI Mode | `dataforseo_ai_mode` | $0.0012 | Google AI Overview citations |

## Configuration

### `project.config`

The single file that adapts the entire system to your brand:

```
brand: Your Brand Name
brand_domain: yourbrand.com
market: US                    # ISO 3166-1 alpha-2
language_code: en             # ISO 639-1
language_label: English
vertical: your industry       # used in GEO prompts and keyword classification
geo_scale: global             # global, regional, national, or local
```

### `.env` (optional, for paid APIs only)

Copy `.env.example` and fill in keys for providers you use:

```
OPENAI_API_KEY=...
PERPLEXITY_API_KEY=...
GEMINI_API_KEY=...
DATAFORSEO_LOGIN=...
DATAFORSEO_PASSWORD=...
```

The system works fully offline without these. They are only needed for `paid_provider_smoke.py`.

## Key Principles

1. **Offline-first** - All analysis runs without network access. Dry-run is the default.
2. **Cost guardrails** - Paid APIs require cost estimation and an approved CSV file.
3. **Brand-agnostic** - Change `project.config`, not code. Any brand, any market, any language.
4. **Evidence-driven** - No content or claims without evidence. Mark uncertainty as `hypothesis`.
5. **Governed wiki** - The operational wiki is the single source of truth, with frontmatter governance.

## Testing

```bash
PYTHONPATH=src python3 -m pytest -v
```

104 tests covering: governance checks, providers, cost guard, approvals, keyword universe, opportunity scoring, sitemap analysis, SERP planning, panel generation, and SEO audit.

## Requirements

- Python 3.11+
- No required dependencies for core functionality (stdlib only)
- Optional: `pip install -r requirements-google-apis.txt` for GSC/GA4 connectors

## Project Structure

```
geo-seo-os/
├── project.config.example       # Edit this for your brand
├── .env.example                 # API keys (optional, paid only)
├── AGENTS.md                    # Rules for AI agents
├── pyproject.toml               # Python package config
├── requirements-google-apis.txt # Optional GSC/GA4 deps
├── src/geo_seo_os/              # Core package (24 modules)
├── tools/geo_seo_os.py          # CLI entry point
├── workflows/                   # Operational scripts
│   └── ingest/                  # Google API connectors
├── prompts/                     # 8 professional AI prompts
├── docs/wiki/                   # Operational wiki (17 pages)
├── tests/                       # 104 pytest tests
├── .factory/droids/             # 4 specialized agents
├── data/                        # Datasets (inputs, processed, schemas)
├── evidence/                    # Historical analysis
├── reports/                     # Generated reports
└── scripts/init_project.py      # Project initializer
```

## License

MIT - use freely for any project.
