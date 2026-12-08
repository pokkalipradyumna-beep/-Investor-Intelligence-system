"""TradeResearch Phase 3 — provider-independent financial data infrastructure.

Pure-logic, standard-library-only. No module here calls any data provider and no
module imports the fundamental scoring engine (intel/fundamentals.py) — the
dependency only ever points the other way (engine reads validated records later).

Layering (one direction only):
    providers.base   (adapter interface)        -> RawResponse
    normalize        (units/periods/provenance) -> canonical model objects
    validate         (checks + classification)  -> ValidationResult + DataQuality
    store            (FinStore interface)        persistence boundary
    ingest           (job tracking/orchestration) ties it together
    coverage         (completeness/freshness)     reports over the store

The model maps 1:1 onto the Supabase schema in
supabase/migrations/0001_phase3_financial_data.sql (authored, not auto-applied).
"""

METHODOLOGY_VERSION = "finstore-v0.1"
PARSER_VERSION = "finstore-parser-v0.1"
