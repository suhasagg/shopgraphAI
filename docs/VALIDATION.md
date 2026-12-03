# Validation and release checklist

## Executed checks

- `python -m pytest -q`: 19 passed, 1 skipped (entire LangGraph workflow/API test module).
- `python -m compileall -q app scripts tests`: successful.
- `node --check app/static/app.js`: successful.
- Direct invocation of the core bundle solver with the demo catalog and budget ₹85,000: three results priced ₹64,400, ₹65,100 and ₹66,100, with 27 modeled checks per build; no search truncation.

The first test run found that partial pair-rule matches could include DDR4 in DDR5 motherboard graph expansion. Memory graph rule paths now require all applicable pair checks to pass. Final candidate validation also rejects incompatible pairs. Graph attribute links remain retrieval evidence, not compatibility proof.

## Live integration (not executed here)

1. Copy `.env.example` to `.env`, replace credentials, then run `docker compose up --build`.
2. Confirm `curl -fsS http://localhost:8000/health/ready` returns ready.
3. Run each of the three README requests, supplying the configured API key. Verify a complete build, a CPU socket mismatch, and compatible memory candidates respectively.
4. Open the storefront and inspect result cards and graph paths. Repeat after setting an OpenAI key and re-ingesting to exercise semantic search and structured intent planning.
5. Run all pytest tests in a fresh Python 3.12 environment with the requirements installed. Test API auth, request body rejection, no-match retries, unknown SKU handling and full builds.
6. Review ingestion behavior with an interrupted import and with catalog revisions before deploying. The present demo catalog does not support live atomic updates.

## Risk and safety

The deterministic rules fail closed on missing values for applicable modeled checks. Rules do not cover all real PC constraints. A selected partial set can pass applicable checks without being a complete configuration. Price optimization does not infer performance preferences. No production performance, security or compatibility certification has been performed. Dependency ranges are bounded but not lockfile-pinned; lock and scan before deployment. Use a reverse proxy for TLS, user-level authentication and quotas. API metrics are protected by configured API key. The supplied database user is the bootstrap user for local development; use separately provisioned read/write identities for deployment. No private customer information or real merchant inventory is stored.
