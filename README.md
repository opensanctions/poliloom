# PoliLoom

**Help build the world's largest open database of politicians.**

[PoliLoom](https://loom.everypolitician.org/) is a community tool for improving politician information on [Wikidata](https://www.wikidata.org/), the free knowledge base behind Wikipedia. We use AI to find missing information about politicians — birth dates, positions held, citizenship, and more.

## How it works

1. **We extract** — AI reads Wikipedia articles to find politician data that's missing from Wikidata
2. **You review** — Log in with your Wikipedia account and decide which proposed changes you'd make on Wikidata, using quotes and sources to judge your confidence
3. **Wikidata improves** — Accepted changes are submitted to Wikidata, making them available to Wikipedia and thousands of other projects

## Why this matters

Journalists investigating corruption, researchers studying democratic backsliding, and civic tech projects tracking representatives all depend on structured political data. But this data is incomplete:

- Many politicians are missing birth dates, positions, or other basic facts
- Information exists in Wikipedia articles but isn't structured in Wikidata
- Manual data entry doesn't scale to 100,000+ political positions worldwide

By spending a few minutes reviewing proposed changes, you directly improve the world's open knowledge infrastructure.

## Local development

1. Start PostgreSQL, Meilisearch, and Playwright with [Podman Quadlet](./quadlet/README.md) on Linux, or provide those services yourself.
2. [Set up the backend](./poliloom/README.md#setup) and [start the API](./poliloom/README.md#run-the-api-server) on port 8000.
3. [Start the review interface](./poliloom-gui/README.md#setup) on port 3000.

## How it's built

PoliLoom combines large-scale data processing with AI extraction:

- Processes the complete Wikidata dump (100M+ entities)
- Uses Pydantic AI with OpenAI by default to extract politician data from Wikipedia articles
- Matches extracted text to Wikidata entities using Meilisearch keyword search
- Proposed changes need human approval before submission to Wikidata

**Backend** ([poliloom/](./poliloom/)): Python, FastAPI, PostgreSQL, SQLAlchemy, Meilisearch

**Frontend** ([poliloom-gui/](./poliloom-gui/)): Next.js, React, TypeScript, Tailwind CSS

## About

PoliLoom is developed by [OpenSanctions](https://opensanctions.org) as part of our mission to make critical data about public figures freely available.

[Join the discussion](https://discuss.opensanctions.org/t/poliloom-loom-for-weaving-politicians-data/121) | [Report an issue](https://github.com/opensanctions/poliloom/issues)
