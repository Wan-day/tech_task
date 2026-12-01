# Sold-out desk

A small tool for the Groupon UK Local sales team (made-up company, case study): today's sold-out
deals, one suggested action per deal with the reason and the £ at stake, flags from the free text
backed by quotes, and a switchable change to the restock routing service.

## How to run

Needs Python 3.14 and [uv](https://docs.astral.sh/uv/).

```
make run     # the rep page on http://127.0.0.1:8000 (uv installs what it needs on first run)
make test    # ruff, mypy, pytest, plus the routing service's own tests; offline, no key
```

The page shows today's sold-outs live from the sandbox, so it needs a sandbox key in `.env`
(copy `.env.example`). Without one it loads and says it can't reach the sandbox. It also reads
the data pack from `data-pack/data/` (not committed; set `DESK_DATA_DIR` to put it elsewhere).
`make run-lan` serves it to a phone on the same Wi-Fi; it is never the default.

The text check runs from a folder of CSVs:

```
uv run --env-file .env python scripts/flag_merchants.py --all --data path/to/data
```

With no network or no key it still runs and marks each merchant "text not checked, no network"
(or "no API key"); merchants already in `cache/llm/` come back from the cache. Other scripts are
listed under "What it does".

## What it does

A page for reps at `/`: today's sold-outs on the team's clock, one card each.

- **What to do**: Call (with roughly £ expected), Email, Don't bother, Skip: automated, or
  Don't call, and the reason in one line. Calls come first, highest £ first.
- **What the notes say**: text flags with the quote and its date, or "not checked".
- **Marks**: a rep can mark a merchant (don't call, call later, email only, closed) and say why.
  The mark is saved to the sandbox and shown on the card. Don't call, closed and email only
  override the suggestion.
- **Rep picker**: `?rep=R10` shows one rep's sold-outs and can be bookmarked on a phone.

The other entry points are scripts in `scripts/`: `restock_analysis.py` (the memo, corrected),
`build_suppressions.py`, `compare_schedules.py` and `suppression_check.py` (routing),
`flag_merchants.py` and `review_sample.py` (text flags), `build_holdout.py` and
`holdout_readout.py` and `holdout_check.py` (the holdout).

## Decisions

### Stack and data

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

### Money

- `scripts/restock_analysis.py` re-runs Priya's memo and then corrects it. The report it writes,
  `results/restock_analysis.md`, is committed: it holds aggregates only.
- Suggested action per sold-out (`restock.py`), checked in this order: do not contact; paused
  after 3 failed attempts; auto-replenish running (skip); then money. Expected net of a call =
  band GP per connected call (A £23.15, B £9.66, C £4.42, D £2.25, from the no-schedule
  analysis) x chance the merchant picks up, less 12 minutes of rep time. Call if that is
  positive. Email if a connected call would pay but the merchant picks up under 50%.
  Otherwise not worth a call.
- The 12 minutes is routing's planning slot per task (`routing/config/routing.json`), not a
  timed figure. Logged talk time averages 7.6 minutes a restock task (median 9.3 for a
  connected call); the rest is dialling and notes, which the CRM doesn't time.
- Money is integer pence with a currency (`money.py`). Rates round half up to the penny; reps
  see whole pounds, rounded half up. Mixed currencies are an error, never summed.

### Routing change

- `routing/` v2.16.0 wires the existing `suppress_soldout_tasks` switch and
  `suppressions.csv`. Off by default; with it off, output is identical to 2.15.0 (golden test
  captured before the change). Promised callbacks are never suppressed. A broken file
  suppresses nothing and warns, so reps get a full list rather than none.
- The suppression list (`scripts/build_suppressions.py`) holds deals with an auto-replenish
  schedule that runs past the freeze (7 Jan 2027). The list can't change during the freeze, so
  a schedule that stops sooner would leave its deal with no task and no top-up; those 19 deals
  keep their tasks. It is regenerated after the freeze, not during it.
- 20% of merchants (fixed hash, separate from the call holdout) are kept back from the
  suppression list and keep their tasks, at Greg's request, so the change can be measured:
  restocked within 14 days, suppressed against kept back. `scripts/suppression_check.py` runs
  that every Monday and says STOP if suppressed deals fall under 65% or more than 10 points
  below kept back. The builder runs it and posts it to Greg and Hana; Merchant Ops holds the
  switch. The ~£2 a call on scheduled deals is still observational: the keep-back measures
  restocks, not GP.
- Deal Alert merchants are not suppressed: without a schedule, alerted sold-outs restock about
  as often as the rest (58% vs 52%), so an alert doesn't make the call unnecessary.

### Text flags

- `flags.py` and `scripts/flag_merchants.py` make one Sonnet call per merchant over its
  rep notes, Deal Alert replies, reviews and refund reasons, with a fixed JSON schema. Five
  flags that change what a rep does: won't restock, prefers email, wants a call, hard to reach,
  refund risk. The AI classifies and quotes; it sets no £. Flags are shown under the
  suggestion, and a recent "won't restock" or "prefers email" flag turns a Call into "Check
  notes first" (see Rep page).
- The AI's answer is untrusted. A flag is kept only if its type is one of the five and its
  quote is found word for word in that merchant's text (ignoring case, spacing and curly vs
  straight quotes). One flag per type.
- Text is cleaned first: CRM sync-replay duplicates dropped; UTF-8 read as Windows-1252
  ("Weâ€™re", "Â£") repaired.
- LLM calls go through the sandbox gateway with httpx (no SDK dependency). Responses are cached
  by request hash in `cache/llm/`, each paid call's tokens and cost are logged to
  `cache/llm/spend.jsonl`, and new calls stop at USD 15. With no network a merchant shows
  "text not checked, no network". Flags hold quotes from the raw text, so they stay in `cache/`.
- Scope of the first run: Renee's 141 merchants plus five of today's sold-outs. Other
  merchants show "not checked" until the script is run for them.

### Rep page

- Today's sold-outs come live from the sandbox on each load (plus one call for
  marks); merchants, schedules, call history and flags are read once from the data pack and
  `cache/flags.json`. The page never calls the LLM, so loading it costs nothing and never
  waits on the model. If the sandbox is down the page says so instead of showing a stale list.
- No login. Marks need a rep id from `reps.csv` as "marked by"; the server checks the mark,
  the reason (3 to 200 characters) and the merchant before writing.
- A "Call" becomes "Check notes first" (no £) when a "won't restock" or "prefers email" flag
  is from the last 6 months; the reason quotes it. Renee's feedback: the page said "Call ≈ £16"
  right above Tasha's "I know - leave it". Older flags only show under the card, because
  people change their minds.
- £ is shown only where the suggestion is to call. "Don't bother" says why without a figure.
- Plain HTML forms, no JavaScript, one column for a phone. Form posts are parsed with the
  standard library so FastAPI's `python-multipart` dependency isn't needed.

### Measurement

- A holdout of 30% of merchants (fixed hash) runs through routing's suppression list after the
  freeze: 6 weeks of sold-outs from 4 Feb 2027, first readout 21 Apr 2027, and a planned second
  stage to 2 Jun 2027 if the answer is still too wide. 60-day GP is a fixed
  secondary (19 May 2027), named now at Priya's suggestion so it isn't picked after the fact.
  Range now: £2 to £17 per connected call, best single estimate about £13 (compared within
  size and prior GP); the bottom allows for calls mostly bringing GP forward (called deals
  restock about 8 days sooner). Design, checks on past data and the
  decision rule: `docs/holdout-design.md`, reviewed by Priya. Dan is fine with the cost (about
  £4,200). Greg wants it raised at the 3 February review with its own page
  (`docs/change-request-holdout.md`), which sets out how held-out merchants are protected: a
  weekly check (`scripts/holdout_check.py`, run by the builder on Mondays) stops the holdout if
  held-out deals trail by more than 15 points at 14 days or 8 points at 30 days. Reps may ring
  any held-out merchant who asks; they stay counted in the holdout. The readout
  (`scripts/holdout_readout.py`) is intention to treat, adjusted for each merchant's prior GP,
  with the unadjusted gap next to it and a bootstrap over merchants.

## Limits / what I would not trust

### Analysis and money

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
- Rep cost is a **placeholder, £25 an hour** (£5 a task); see "What was cut". It decides
  whether band B, C and D calls pay, so treat those suggestions as provisional.
- The 50% pick-up line for "email instead" is a judgement call, not fitted to data.
- One value per band: a large merchant in band B gets the same £ per connected call as a small
  one.
- The schedules export has no new schedules after early August 2026, though the rest of the pack
  runs to October. If it's old, newer schedules are missing from the list (those deals simply
  keep their tasks) and some listed schedules may have ended since. Hana doesn't know which;
  whether Merchant Ops pulls a fresh export is Greg's call. The weekly stop check would catch
  deals left sold out.
- A schedule cancelled early without an end date would keep its deal suppressed until the list
  is regenerated.

### Text flags

- Notes are cut off at 500 characters in the export; a flag can miss what came after.
- Text flags were checked by one rep on 15 flags (3 of each type, picked at random from her
  merchants). She said what she'd do with each merchant (ring, leave, sorts itself) rather
  than whether each flag was true. So the check is on flags that point to an action:
  - Of the 9 such flags (won't restock, prefers email, wants a call), her call matched on 8.
    The miss: The Bloom Aesthetics, flagged "prefers email", which she'd ring.
  - On Clover Spa, "won't restock" matched her "leave it", but for the wrong reason: the flag
    came from a customer's hearsay about the owner selling up; she says it sorts itself.
  - The other 6 are warnings (hard to reach, refund risk). Her answers neither confirm nor
    contradict them.

  15 flags from one rep is a small check, not a measured accuracy. The "why" sentence is the
  AI's wording; the quote and date come from the data.
- Flags are per merchant, not per sold-out: an old complaint can outlive the problem. Each flag
  shows its date so the rep can judge.

### Rep page

- Anyone who can open the page can set a mark as any rep: there is no login.
- Suggestions on the page assume the sold-out's task has had no failed attempts yet (it was
  created today). Merchants paused in routing for earlier failed attempts are not paused here.
- The first page load after start takes about 2 seconds (pick-up rates are worked out once
  per team date); later loads are one or two sandbox calls.
- Do-not-contact comes from Sales Ops' data and always wins on the page. It can be out of date:
  Renee says Ivy Beauty Lounge Wakefield (M11377, marked do-not-contact) "got help now and
  wants more, ring her". A rep's mark can't override it; the fix belongs in Sales Ops' data.

### Holdout

- The holdout answers to about ±£10 per connected call after 6 weeks (±£7.50 after 12): enough
  to say whether calls pay, not to set a per-band value. On its own, 30-day GP can't show
  whether calls add GP or only bring it forward; the 60-day readout is for that.

## What was cut and why

- Refund risk in the per-sold-out value. The 30-day GP is already net of early refunds; late
  refunds can't be traced to a sold-out with this data. Left for the text flags to pick up.
- A real loaded cost of rep time. Neither Dan nor Priya has one, finding it in finance didn't
  fit the time, and Dan said to keep a placeholder: £25 an hour, one constant
  (`rep_cost_per_hour` in `restock.py`). At that rate a task costs £5, so band C (£4.42 per
  connected call) and band D (£2.25) never pay, and band B (£9.66) pays only when the merchant
  picks up more than about half the time. Change the constant when finance gives a figure;
  nothing else needs to move.
- A public link. The page runs on your machine; `make run-lan` serves it on the local network
  for a phone on the same Wi-Fi. A tunnel (ngrok, Cloudflare) would give a real link but
  exposes the machine and the sandbox key's write access to anyone with the URL.
- Running the text check from the page for merchants not yet checked. They show "not checked";
  `scripts/flag_merchants.py` checks them in a batch.

## How AI was used

In the product:

- **Text flags** are the one place the product calls an LLM (Sonnet 5.5, through the sandbox
  gateway). It only classifies and quotes, and sets no £. A recent "won't restock" or
  "prefers email" flag can turn a Call into "Check notes first"; nothing else changes.
- How it's checked:
  - Every flag's quote must be found word for word in that merchant's text, or the flag is
    dropped. On the first run none were dropped.
  - A 10-merchant sample was read by hand before the full run. It turned up two prompt fixes:
    "prefers email" was used when a rep switched channel, and a date in the "why" was wrong.
  - Known cases match: Kirkgate is flagged hard to reach and wants a bigger cap; Wren Brow &
    Lash has no flags.
  - A rep checked 15 flags: 8 of the 9 that point to call or don't call matched what she'd
    do (see Limits).
- **Spend:** USD 0.71 in total, with a cache and a USD 15 stop.
- **Kept out of the LLM on purpose:** the money (`restock.py`, `money.py`), pick-up chance,
  routing, the suppression list and the holdout are plain code with tests.

In building it:

- Claude Code (Opus) wrote most of the code, analysis and drafts, one branch and pull request
  per change. Every PR was reviewed and merged by hand.
- Numbers were checked against data before use:
  - Priya's memo was reproduced exactly (£11.08) before anything was corrected.
  - The holdout readout was run on past data with no real holdout and reads about £0.
  - The stop check was run on past sold-outs.
- Messages to colleagues were drafted with it and sent by me. Agreements in this README and the
  change request are only what people wrote back.
- The AI sessions are handed in separately with the submission, not kept in the repo
  (`sessions/` is gitignored).
