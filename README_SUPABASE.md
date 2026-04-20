# Supabase Setup

Run the following SQL in your Supabase project's **SQL Editor** (Dashboard → SQL Editor → New query).

## Tables

```sql
CREATE TABLE news_analysis (
  id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
  title text,
  source text,
  asset text,
  action text,
  confidence int,
  reason text,
  is_fake bool DEFAULT false,
  confirmed bool DEFAULT false,
  created_at timestamptz DEFAULT now()
);

CREATE TABLE signals (
  id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
  asset text,
  action text,
  confidence float,
  sources text[],
  news_ids uuid[],
  created_at timestamptz DEFAULT now()
);

CREATE TABLE trades (
  id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
  symbol text,
  side text,
  qty float,
  price float,
  confidence float,
  signal_id uuid,
  pnl float,
  created_at timestamptz DEFAULT now()
);

CREATE TABLE source_scores (
  id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
  source text UNIQUE,
  score float DEFAULT 50,
  total_trades int DEFAULT 0,
  profitable_trades int DEFAULT 0,
  updated_at timestamptz DEFAULT now()
);

CREATE TABLE equity_snapshots (
  id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
  portfolio_value float,
  cash float,
  daily_pnl float,
  recorded_at timestamptz DEFAULT now()
);
```

## Recommended indexes

```sql
CREATE INDEX ON news_analysis (created_at DESC);
CREATE INDEX ON signals (created_at DESC);
CREATE INDEX ON trades (created_at DESC);
CREATE INDEX ON trades (symbol);
CREATE INDEX ON equity_snapshots (recorded_at DESC);
```

## Row Level Security (optional, for anon key)

If using the **anon** public key, enable RLS and add insert/select policies per table.
If using the **service_role** key (server-side only), RLS can remain disabled.

## Environment variables

Add to `.env`:

```
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-anon-or-service-role-key-here
```
