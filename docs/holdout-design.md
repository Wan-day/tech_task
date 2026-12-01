# Restock-call holdout: design

Draft for Priya's review. Code: `src/desk/holdout.py`, `scripts/holdout_readout.py`,
`scripts/build_holdout.py`.

## Question

What is a restock call worth? The memo's £11.08 per connected call (£14.79 on sold-outs with no
auto-replenish schedule, after cleaning) compares called with uncalled sold-outs. Reps choose whom
to call, and called deals restock sooner (11 days against 19), so part of that gap may be choice
or timing. A holdout takes the choice away.

## Design

- **Unit: the merchant.** A rep talks to a merchant about all their deals, so holding out one
  deal and calling about another would blur the result.
- **Assignment:** a merchant is held out if `sha256("desk-restock-holdout-2027:" + merchant_id)`
  falls in the bottom 30%. It's fixed, random and anyone can recompute it. 856 of 2,965
  contactable merchants (28.9%).
- **Who is in it:** sold-outs with no running auto-replenish schedule. Scheduled deals get no
  task in either arm (the routing change already suppresses them). Do-not-contact merchants are
  left out.
- **How:** held-out merchants go into routing's `suppressions.csv` as merchant-only rows
  (`source = desk:holdout`), so routing creates no restock task for them. The rep page shows
  "Holdout: don't call" on their cards. Promised callbacks still happen: routing never
  suppresses them.
- **Dates:**
  - The change goes to the review on Wednesday 3 February 2027, after the freeze.
  - Sold-outs from 4 February to 17 March 2027 (6 weeks).
  - First readout on 21 April 2027, once the last sold-out's 30 days have closed.
  - Planned second stage to 28 April, final readout 2 June 2027 (see the decision rule).

## Analysis (fixed in code before it starts)

- **Outcome:** 30-day GP after the sold-out, per sold-out, as in the memo.
- **Comparison:** everyone assigned to the call arm against everyone held out, whether or not a
  call happened (intention to treat). Reps calling held-out merchants anyway can't bias it, only
  shrink it. The share of held-out sold-outs with a connected call is reported to show how much.
- **Adjustment:** each merchant's mean GP per sold-out in the 180 days before the start (band
  mean if none). This is the CUPED regression adjustment: same expected answer, and on past data
  the interval is about a quarter narrower.
- **Interval:** 95% bootstrap, resampling merchants, not sold-outs.
- **Per connected call:** the gap divided by the difference in connected-call share between the
  arms.
- **By band:** reported, but band A is noisy; treat it as secondary.
- **Checks:** restock rate, refunds, and whether held-out merchants run fewer deals afterwards.

## What to expect

Checked on past data with the same assignment and no real holdout. The gap should be about £0,
and it was:

| Sold-outs | Gap per sold-out | 95% interval |
|---|---|---|
| 6 weeks from 1 Jun 2026 | −£0.29 | −£3.42 to £2.76 |
| 12 weeks from 4 May 2026 | −£1.20 | −£3.59 to £1.16 |
| 25 weeks from 2 Mar 2026 | −£0.37 | −£2.60 to £1.74 |

About a third of sold-outs get a connected call, so ±£3.10 per sold-out is about ±£10 per
connected call after 6 weeks, and about ±£7.50 after 12. Longer barely helps: the same merchants
keep selling out.

**Range now: £5 to £17 per connected call.** The top is the cleaned no-schedule estimate (£14.79)
with some room. The bottom allows for calls only bringing GP forward and for reps calling
merchants who were going to do well anyway.

## Decision rule at the first readout (21 April)

Break-even for a connected call is the rep cost per task divided by the chance the merchant
picks up: £5 ÷ about 70% ≈ £7 at the placeholder rep cost.

- If the interval for a connected call lies wholly above or wholly below £7: stop. The answer
  is enough to decide whether calls pay.
- If it includes £7: run the planned second stage to 28 April. Final readout 2 June.
- Stop early if merchants complain about not being called (reps can mark it on the page).

## Cost

Held-out sold-outs lose the call's value. At £14.79 per connected call that is about £700 of GP
a week (£240 to £810 across the range), so about £4,200 for 6 weeks. The true cost is lower,
because routing gives the freed rep time to tasks that were carried over.

## What it won't tell us

- GP after 30 days: whether calls add GP or only bring it forward.
- Precise per-band values, especially band A.
- The value of a call on scheduled deals. Those are suppressed with no holdout.

## Questions for Priya

1. Is intention to treat with the prior-GP adjustment what you'd use, or would you rather have
   the unadjusted gap as the main number?
2. Is 30-day GP right, or should the readout wait for 60 days to catch GP brought forward?
3. Does merchant-level bootstrapping match how you'd cluster?
