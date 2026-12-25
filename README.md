# Provisio

[![Apache 2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Streamlit](https://img.shields.io/badge/streamlit-1.40+-FF4B4B.svg)](https://streamlit.io)
[![Status](https://img.shields.io/badge/status-research%20artifact-orange.svg)](#status)

A multi-tenant Business Intelligence artifact that puts SME business KPIs and digital signals on the same view, quantifies their relationship, and surfaces prioritised recommendations through an optional LLM-mediated fusion layer.

This repository is the public reference implementation of a research artifact described in a paper presented at CAPSI 2026 (26th Conference of the Portuguese Association for Information Systems, Coimbra, 8–10 October 2026; proceedings to appear in the AIS eLibrary). See [CITATION.cff](CITATION.cff). The production instance used in the case study is private and not publicly accessible (see [Status](#status)).

## What you can do here

- **Run the demo locally with synthetic data**, no Google Cloud credentials needed.
- **Read the architecture** of a production multi-tenant BI artifact: see [ARQUITECTURA.md](ARQUITECTURA.md).
- **Cite the artifact** in your own work: see [CITATION.cff](CITATION.cff).
- **Replicate the paper's evaluation** offline, with no credentials and no cloud: see [`replication/`](replication/) — a runnable evaluation harness over frozen, provenance-documented data snapshots (`cd replication && python3 -m unittest discover -s tests`; Python 3.10+, standard library only).
- **Adapt one of the connectors** to a different SaaS source by following the contract in `visio/connectors/`.

## Quick start (synthetic, ~2 min)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run visio/app.py
```

The demo opens in your browser, lists three synthetic tenants, and renders the methodological page template (`visio/pages/tenant_template.py`) for any of them. No external API is contacted.

## Using your own data

The connectors in `visio/connectors/` return synthetic series only: no Google client ships with this release, and setting credentials does not switch the demo to live data. To read your own sources:

1. Install the cloud extras: `pip install -r requirements-cloud.txt`.
2. Replace the body of each connector's read function (`read` in `ga4.py`, `search_console.py` and `google_ads.py`; `read_finops` and `read_kpi` in `bigquery.py`) with a call to your client, returning the same DataFrame columns.
3. Declare your tenants in `TENANT_PROFILES` (`visio/synthetic/`), which is what the demo reads. `visio/tenants/tenants.example.toml` only documents the shape of a production declaration; no code loads it.

The L3 LLM layer is a deterministic stub; bring your own model by replacing `visio/llm/stub.py`.

## Repository layout

```
proVisio/
├── ARQUITECTURA.md                  Architecture, OSS shares, replicability table
├── CITATION.cff                     Cite the artifact / paper
├── LICENSE                          Apache-2.0
├── README.md                        This file
├── VERTICALS.md                     Sector variants: invariant core vs per-sector config
├── requirements.txt                 Demo dependencies (synthetic only)
├── requirements-cloud.txt           Optional Google Cloud connectors
├── replication/                     Offline replication package of the CAPSI 2026 paper
├── scripts/smoke.py                 One-command check of the demo
└── visio/
    ├── app.py                       Streamlit entry point
    ├── auth.py                      Email-based tenant routing (no secrets)
    ├── widgets/                     Reusable, sector-agnostic widgets
    │   ├── ga4.py
    │   ├── search_console.py
    │   ├── google_ads.py
    │   ├── finops.py
    │   └── kpi_card.py
    ├── connectors/                  Source readers (each one swappable)
    │   ├── ga4.py
    │   ├── search_console.py
    │   ├── google_ads.py
    │   └── bigquery.py
    ├── llm/
    │   └── stub.py                  Deterministic L3 stub
    ├── synthetic/
    │   └── generator.py             Realistic, non-attributable mock series
    ├── tenants/
    │   └── tenants.example.toml     Tenant declaration shape
    └── pages/
        └── tenant_template.py       The single sanitised page template
```

The original production deployment (v1, retired on 17 September 2026) used the same `visio/widgets/` and `visio/connectors/` packages and added one private page per tenant. Tenant pages and the Core API are not part of this public release.

## Status

Research artifact. The CAPSI 2026 paper introduces the artifact methodologically; this repository is its reference implementation. The case-study instance now runs as a private reimplementation (v2) with the same layered design; see [ARQUITECTURA.md](ARQUITECTURA.md#deployment-status-october-2026). The research line continues with empirical case studies on Iberian SMEs.

The 20-60-20 collaboration framework that organises the artifact's human-AI split has prior validations in two adjacent domains; see [ARQUITECTURA.md](ARQUITECTURA.md) §"The 20-60-20 collaboration model" for the cite chain.

What this repository ships is the sector-agnostic method. The products derived from it are sector variants — **proVisio Media** (news and media), **proVisio Educatio** (education and training) and **proVisio Commercio** (retail and D2C) — configuration packs over this same core, not forks of it. The boundary is recorded in [VERTICALS.md](VERTICALS.md); none of the variants exists as running code in this repository.

## Responsible AI

The artifact is classified as **limited risk** under the EU AI Act (Reg. UE 2024/1689). Its design follows the seven principles of the EU AI HLEG (2019), the controls of ISO/IEC 42001:2023 are scoped as the management framework, and every recommendation produced by the LLM layer is logged with the assembled prompt, the model identifier, and the operator who acted on it. See [ARQUITECTURA.md](ARQUITECTURA.md) for the mapping.

## Contributing

Issue reports, replication studies, and connector contributions are welcome. The artifact is research code: it values clarity over generality, and connector implementations are deliberately minimal so that a reviewer can audit each one in a single sitting.

## Citation

Cite the CAPSI 2026 paper listed under `preferred-citation` in [CITATION.cff](CITATION.cff). The DOI will be added there once the proceedings are published.

## License

Apache License 2.0. See [LICENSE](LICENSE).
