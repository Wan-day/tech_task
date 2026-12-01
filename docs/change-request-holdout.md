# Change request: restock holdout, 4 February to 17 March 2027

For: Greg · Change review on Wednesday 3 February 2027 · Draft 1

Design and analysis: `docs/holdout-design.md` (reviewed by Priya). Dan is OK with the cost.
This page is about the merchants.

## What changes

- 856 merchants (30% of those we may contact, picked by a fixed hash of the merchant id) are
  added to `input/suppressions.csv` as merchant-only rows, `source = desk:holdout`.
- For sold-outs from 4 February to 17 March, routing creates no restock task for them. The
  rep page shows "Holdout: don't call" on their cards.
- That's about 140 sold-outs a week, on deals with no auto-replenish schedule.

## Why

Reps choose whom to call, so today's figure for a call (about £13 per connected call, range £2
to £17) can't be trusted. Called deals restock sooner, so part of it may be GP arriving early. A
holdout is the only way to get a number Dan can take upstairs. First readout 21 April, 60-day
check 19 May.

## What held-out merchants still get

- **Deal Alert emails**, as today: the automatic "you've sold out, top up here" email.
- **Promised callbacks.** Routing never suppresses them.
- **A call if they ask for one.** Any rep can ring a held-out merchant who asks, or one the rep
  is worried about. They stay counted in the holdout, so the measurement survives; it only
  makes the gap smaller.

What they lose is the routine restock call. In past data, sold-outs nobody called restocked
within 30 days nearly as often as called ones (50% against 54%), but later: 19% against 39%
within 14 days.

## Stop condition

- **Who watches:** me, every Monday from 22 February. I run `scripts/holdout_check.py`, which reads
  sold-outs from the sandbox, and post the result in this thread.
- **Stop if:**
  - held-out deals restocked within 14 days trail the call group by more than 15 points. About 7
    is expected, because calls speed restocks up. Readable from 22 February.
  - held-out deals restocked within 30 days trail by more than 8 points. About 1 to 2 is
    expected. Readable from 8 March.
  - more held-out merchants end up with no live deals than in the call group, by 5 points or
    more. Checked by hand from the monthly merchant figures, from 5 April.
  - a merchant or rep complains that a held-out merchant is stuck. That merchant is called the
    same day, and if it happens more than once we stop.
- The 14- and 30-day rules wait until each group has 100 sold-outs counted.
- On past data, with nobody held out, the two groups were within 2 to 3 points of each other at
  14 days.

## Who stops it, and rollback

Hana's team removes the `desk:holdout` rows from `suppressions.csv`. Held-out merchants get tasks
again from the next morning. The routing switch and this week's scheduled-deal list are not
touched. **Greg:** on a STOP, can Hana's team do this the same day without a further OK?

## Risk

- **Lost GP:** about £700 a week at today's estimate (Dan's OK).
- **A held-out merchant who needed a call and didn't ask:** this is what the stop rules are for.
  The 30-day rule is the one that shows merchants left stuck, not just slower.
- **Reps calling held-out merchants routinely:** it shrinks the measured effect, not the
  merchants' service. The readout reports how many held-out sold-outs got a connected call.
