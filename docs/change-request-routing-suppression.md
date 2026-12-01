# Change request: stop restock tasks on deals auto-replenish already tops up

For: Greg · Wednesday change review · Draft 4

Hana has read the routing diff and this page. She confirms the routing and rollback parts:
the overrides file has only `priors.restock`, and `routing.json` is the one place for the
switch.

## What changes

- Routing 2.16.0 reads one switch, `suppress_soldout_tasks` in `config/routing.json`, and a
  list, `input/suppressions.csv`. With the switch on, a listed deal's sold-out gets no restock
  task. Promised callbacks always stay.
- The switch ships **off**: with it off, routing's output is exactly 2.15.0's (tested).
- The list has 1,186 deals with an auto-replenish schedule that runs past the freeze.
- **20% of merchants are kept back** (fixed hash): their 315 scheduled deals keep their tasks.
- **Ask:** deploy with the list before Monday, then switch on.

## Why

Deals on a running schedule restock 96% of the time without a call. A call there adds about
£1.73 of GP and costs 12 minutes of rep time. The change frees about 100 tasks (20 rep hours)
a week for deals with no schedule, where a connected call adds about £14.79.

## How we'll know it worked

Every week: tasks not created, and the share restocked within 14 days, suppressed deals against
kept-back deals. They should match. On past sold-outs, with nothing suppressed, they were 74%
and 71%. A 10-point drop would show by the end of the freeze.

## Stop condition

- **Who watches:** me, every Monday from 14 December (restock numbers from 21 December). I run
  `scripts/suppression_check.py` and post the result in this thread.
- **Stop if:**
  - suppressed deals restock under 65% within 14 days (76% is usual), or
  - they restock more than 10 points below kept-back deals (once each group has 30 or more), or
  - anyone reports a listed deal stuck sold out because nobody called.
- **Who switches off:** Merchant Ops. Hana says turning it off is safe. She will do it the same
  day on a STOP without waiting for a further OK, **if Greg agrees to that here in the thread.**

## Rollback

Set `suppress_soldout_tasks` to `false` in `config/routing.json`. Nothing else; the list can stay.
The next morning's plan is back to normal.

## Risk

- **A listed deal stops topping up:** it sits sold out with no call. The stop check watches
  for this.
- **The schedules export may be old.** Neither the export nor the sandbox has a schedule starting
  after 4 August 2026. Nobody has checked whether that's real or a stale snapshot (Hana hasn't
  looked). If it's stale, schedules ended since August are still listed. A fresh pull before
  Monday would settle it; that would be Hana's team, and I've asked.
- **An override takes over:** `env_overrides.json` beats `routing.json`. Keep the switch out of
  it; a test fails if the shipped file sets it.
- **Bad list file:** nothing is suppressed and the run log warns. Reps never get an empty list.

## How the deals were picked, and keeping the list current

- A deal is listed if its schedule started by 1 December, ends after 7 January or never, and
  its merchant isn't kept back.
- 19 deals whose schedule ends during the freeze keep their tasks.
- Deal Alert merchants aren't listed: an alert is an email, not a top-up.
- After 7 January the list is rebuilt (`scripts/build_suppressions.py`) and brought to the
  Wednesday review.

Noted, not changed: `env_overrides.json` still sets the restock priors to 0.46 / 0.43, which
flattens the ranking of every restock task. Merchant Ops can look at it after the freeze.
