-- ============================================================================
-- TradeResearch Phase 3 — provider-independent FINANCIAL DATA schema + RLS
--
-- AUTHORED, NOT AUTO-APPLIED. Run manually in the Supabase SQL editor AFTER
-- review. Idempotent (IF NOT EXISTS / CREATE OR REPLACE). It ADDS shared,
-- read-only reference tables and does NOT touch the existing per-user tables in
-- supabase/schema.sql (profiles, holdings, watchlist, …) — existing user-level
-- RLS is left exactly as-is.
--
-- Access model (brief §4):
--   * Canonical financial data is WORLD-READABLE to signed-in users (select to
--     authenticated), but WRITABLE ONLY by the service role (the GitHub Actions
--     ingestion job). The anon/public role gets no write and, by default here,
--     no read (tighten/loosen per the approved access model — see the grant block).
--   * Users can never modify verified financial records (no insert/update/delete
--     policy is granted to authenticated).
--   * The service-role key is used only server-side and is never in the frontend.
-- ============================================================================

-- ── 1. companies (deduplicated; ISIN is the cross-provider key) ──────────────
create table if not exists public.fin_companies (
  internal_id text primary key,
  name        text not null,
  isin        text unique,                 -- nullable: not every provider supplies it
  nse_symbol  text,
  bse_code    text,
  exchange    text not null default 'NSE',
  sector      text,
  industry    text,
  active      boolean not null default true,
  listing_meta jsonb not null default '{}'::jsonb,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index if not exists fin_companies_symbol_idx on public.fin_companies (nse_symbol);

-- ── 2. data providers + 3. provider identifier mappings ─────────────────────
create table if not exists public.fin_providers (
  name       text primary key,             -- 'upstox','dalalos','eodhd',...
  kind       text,                         -- 'broker','aggregator','filings','market'
  reliability_tier text,                   -- RELIABLE | SUPPLEMENTARY | ...
  notes      text
);
create table if not exists public.fin_identifier_map (
  internal_id text not null references public.fin_companies(internal_id) on delete cascade,
  provider    text not null references public.fin_providers(name) on delete cascade,
  provider_symbol text,
  provider_isin   text,
  extra       jsonb not null default '{}'::jsonb,
  primary key (internal_id, provider)
);

-- ── 5. ingestion jobs ───────────────────────────────────────────────────────
create table if not exists public.fin_ingestion_jobs (
  job_id      uuid primary key,
  kind        text not null,               -- full|annual|quarterly|shareholding|...
  status      text not null,               -- PENDING|RUNNING|COMPLETED|PARTIALLY_COMPLETED|FAILED
  provider    text references public.fin_providers(name),
  started_at  timestamptz,
  finished_at timestamptz,
  companies_processed int not null default 0,
  records_received int not null default 0,
  records_accepted int not null default 0,
  records_rejected int not null default 0,
  failures    jsonb not null default '[]'::jsonb
);

-- ── 6. raw provider responses (preserved verbatim; brief §5) ────────────────
create table if not exists public.fin_raw_responses (
  id            bigint generated always as identity primary key,
  provider      text not null,
  endpoint      text not null,             -- data category
  company_ref   text not null,             -- identifier used in the request
  http_status   int,
  body          jsonb,                     -- the untouched response
  retrieval_date timestamptz not null,
  period_hint   text,
  parser_version text,
  meta          jsonb not null default '{}'::jsonb
);

-- ── 7. reporting periods ─────────────────────────────────────────────────────
create table if not exists public.fin_periods (
  id           bigint generated always as identity primary key,
  period_end   date not null,              -- the FINANCIAL REPORTING date
  period_type  text not null,              -- annual|quarterly
  basis        text not null default 'unknown', -- standalone|consolidated|unknown
  fiscal_year  int,
  fiscal_quarter int,
  unique (period_end, period_type, basis)
);

-- ── 8/9. financial statement records + line items ───────────────────────────
-- A statement is unique per (company, type, period, basis, provider) so MULTIPLE
-- providers can hold the SAME period. Restatements get a new row with restated_of.
create table if not exists public.fin_statements (
  record_id     uuid primary key default gen_random_uuid(),
  internal_id   text not null references public.fin_companies(internal_id) on delete cascade,
  statement_type text not null,            -- income|balance|cashflow
  period_id     bigint not null references public.fin_periods(id),
  provider      text not null references public.fin_providers(name),
  currency      text not null default 'INR',
  unit          text not null default 'crore',
  quality       text not null default 'UNVERIFIED',
  validation_status text,
  restated_of   uuid references public.fin_statements(record_id),
  filing_date     date,                    -- publication date (distinct from period_end)
  retrieval_date  timestamptz,             -- provider retrieval (distinct again)
  ingestion_date  timestamptz not null default now(),  -- internal ingestion
  validation_date timestamptz,             -- last validation
  source_url    text,
  parser_version text
);
-- Uniqueness must be an EXPRESSION INDEX, not a table UNIQUE constraint: Postgres
-- does not allow an expression (coalesce(...)) in a UNIQUE/PRIMARY KEY constraint.
-- Treating a NULL restated_of as '' lets an original and its restatement coexist
-- while still forbidding a true duplicate (same company/type/period/provider/chain).
create unique index if not exists fin_statements_identity_uidx
  on public.fin_statements (
    internal_id, statement_type, period_id, provider, coalesce(restated_of::text, ''));
create table if not exists public.fin_line_items (
  record_id     uuid not null references public.fin_statements(record_id) on delete cascade,
  key           text not null,             -- canonical key, e.g. 'revenue'
  value         numeric,                   -- normalised (crore); NULL = missing, never 0
  reported_label text,                     -- provider's original label, preserved
  reported_value numeric,                  -- provider's original value, preserved
  primary key (record_id, key)
);

-- ── 10. shareholding ─────────────────────────────────────────────────────────
create table if not exists public.fin_shareholding (
  internal_id   text not null references public.fin_companies(internal_id) on delete cascade,
  period_end    date not null,
  provider      text not null references public.fin_providers(name),
  promoters     numeric, fii numeric, dii numeric, public_sh numeric,
  government    numeric, promoter_pledge numeric,
  retrieval_date timestamptz, ingestion_date timestamptz not null default now(),
  quality       text not null default 'UNVERIFIED',
  primary key (internal_id, period_end, provider)
);

-- ── 11. corporate actions ────────────────────────────────────────────────────
create table if not exists public.fin_corporate_actions (
  id            bigint generated always as identity primary key,
  internal_id   text not null references public.fin_companies(internal_id) on delete cascade,
  action_type   text not null,             -- dividend|split|bonus|rights|buyback|merger|other
  ex_date       date,
  amount        numeric,
  ratio         text,
  details       text,
  provider      text references public.fin_providers(name),
  retrieval_date timestamptz
);

-- ── 12. provider-reported ratios (CROSS-CHECK only, never the source of truth) ─
-- A PRIMARY KEY cannot contain an expression (coalesce(...)) and its columns must
-- be NOT NULL, but period_end is intentionally nullable. So use a surrogate PK and
-- enforce the intended identity (one row per company/provider/metric/period, a NULL
-- period treated as a single sentinel row) through a unique expression index.
create table if not exists public.fin_provider_ratios (
  id            bigint generated always as identity primary key,
  internal_id   text not null references public.fin_companies(internal_id) on delete cascade,
  provider      text not null references public.fin_providers(name),
  metric        text not null,             -- pe|pb|roe|roce|roa|ev_ebitda
  company_value numeric,
  sector_value  numeric,
  period_end    date,
  retrieval_date timestamptz
);
create unique index if not exists fin_provider_ratios_identity_uidx
  on public.fin_provider_ratios (
    internal_id, provider, metric, coalesce(period_end, '1900-01-01'));

-- ── 13. validation results + 14/15. provenance & freshness live on the rows ──
create table if not exists public.fin_validation_results (
  id            bigint generated always as identity primary key,
  record_id     uuid references public.fin_statements(record_id) on delete cascade,
  ok            boolean not null,
  quality       text not null,
  issues        jsonb not null default '[]'::jsonb,
  evidence      jsonb not null default '{}'::jsonb,
  validated_at  timestamptz not null default now()
);

-- ── RLS: read-only reference data for signed-in users; writes service-role only ─
do $$
declare t text;
begin
  foreach t in array array[
    'fin_companies','fin_providers','fin_identifier_map','fin_ingestion_jobs',
    'fin_raw_responses','fin_periods','fin_statements','fin_line_items',
    'fin_shareholding','fin_corporate_actions','fin_provider_ratios',
    'fin_validation_results'
  ] loop
    execute format('alter table public.%I enable row level security;', t);
    -- read for signed-in users (adjust to the approved access model if anon read is wanted)
    execute format('drop policy if exists "read ref" on public.%I;', t);
    execute format(
      'create policy "read ref" on public.%I for select to authenticated using (true);', t);
    -- NO insert/update/delete policy for authenticated → users cannot modify data.
    -- The service role bypasses RLS, so the ingestion job (service-role key) writes.
  end loop;
end $$;

-- Raw responses may be sensitive under some provider licences: keep them
-- service-role-only (no read policy) unless a licence clears broader access.
drop policy if exists "read ref" on public.fin_raw_responses;
