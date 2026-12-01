# Sold-out desk

A small tool for the Groupon UK Local sales team (made-up company, case study): today's sold-out
deals, one suggested action per deal with the reason and the £ at stake, flags from the free text
backed by quotes, and a switchable change to the restock routing service.

## How to run

Needs Python 3.14 and [uv](https://docs.astral.sh/uv/).

```
uv sync
make run     # app on http://127.0.0.1:8000
make test    # ruff, mypy, pytest, plus the routing service's own tests
```

`make run-lan` binds to all interfaces so the page can be tried on a phone on the same network.
It is never the default.

Sandbox access needs a key in `.env` (see `.env.example`). Tests never need it.

## What it does

Nothing yet beyond a health check. Filled in as features land.

## Decisions

- FastAPI + Jinja2 server-rendered pages: one process, plain HTML forms that work on a phone,
  no JS build step. httpx for the sandbox client (timeouts, easy to fake in tests).
- `routing/` is Merchant Ops' service, committed unmodified first so the change to it is one
  readable diff. It keeps its own style and stdlib `unittest`; our ruff/mypy config skips it,
  but `make test` runs its tests.
- The raw data pack and the hiring-team brief are not committed: they come from the Desk.
- pandas for the data work (joins and group-bys over ~45k sold-outs). Money columns are
  converted to integer pence on load; averages are reported rounded to the penny.
- Connected call = a call of 120 s or more logged against the sold-out: Priya's definition, kept
  so results compare with her memo.
- Chance a merchant picks up (`connect.py`): per restock task over the last 365 days, tried by
  phone (a call, or a "Left voicemail" note, as voicemails have no call row) vs connected (a
  call of 120 s+). Pulled towards the band rate with a weight of 5 tasks, because the median
  merchant has 3. No history means the band rate. Band rates: A 80%, B 77%, C 64%, D 50%.
- CRM sync-replay duplicates are rows identical except for `activity_id` (526 rows). Dropped.
- 1,430 "Deal Alert sent" rows are logged as 1-3 s calls under one rep id, all in February 2026
  (the CRM migration). They are automation, not rep work, so they are dropped.
- A sold-out is "on a schedule" when an auto-replenish schedule on that deal was running on the
  sold-out date. There is no flag in the export, so this is my join rule.
- A Deal Alert "acted on" a sold-out if a `sold_out` alert went to the deal 0-3 days after.

- `scripts/restock_analysis.py` re-runs Priya's memo and then corrects it. The report it writes,
  `results/restock_analysis.md`, is committed: it holds aggregates only.

## Limits / what I would not trust

- The schedule and alert joins are my rules, not something Merchant Ops records. A schedule
  that was paused but not ended would still count as running.
- Pick-up chance only knows about logged attempts. A merchant reps have stopped ringing (Renee's
  Kirkgate, M10004: no restock calls logged) gets the band rate, not "never picks up". The
  prior weight of 5 is a judgement call.
- The call effect is observational, as in the memo. Comparing within band and prior merchant GP
  barely moves it, but that rules out only one kind of selection. A holdout is the real test.
- The 30-day GP window rewards speed: called deals restock in about 11 days against 19. Some of
  that GP may only have arrived sooner, not been added.
- Refunds after day 30 cannot be traced to a sold-out (`refunds.csv` has only typed-reason
  refunds, and `merchant_months.csv` is per merchant), so the effect is not net of them.
- The band A call effect on scheduled deals rests on 48 calls.

## What was cut and why

-

## How AI was used

- Claude Code read the brief, summarised it and set up the project skeleton. Sessions are
  exported under `sessions/`.
