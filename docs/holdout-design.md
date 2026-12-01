# Restock-call holdout: design

Reviewed by Priya on 1 December. Her changes are in: the unadjusted gap is shown next to the
adjusted one, 60-day GP is a fixed secondary, and there's a check on which reps make up the
holdout. Code: `src/desk/holdout.py`, `scripts/holdout_readout.py`, `scripts/build_holdout.py`.

## Question

What is a restock call worth? The memo's £11.08 per connected call compares called with
uncalled sold-outs. Splitting out deals on auto-replenish makes the figure bigger, not smaller:
£14.79 on sold-outs with no schedule. Reps choose whom to call, and called deals restock sooner
(a median of 10 days against 18), so part of that gap may be choice or timing. A holdout takes
the choice away.

## Design

- **Unit: the merchant.** A rep talks to a merchant about all their deals, so holding out one
  deal and calling about another would blur the result.
- **Assignment:** a merchant is held out if `sha256("desk-restock-holdout-2027:" + merchant_id)`
  falls in the bottom 30%. It's fixed, random and anyone can recompute it. 856 of 2,965
  contactable merchants (28.9%).
- **Who is in it:** sold-outs with no running auto-replenish schedule. Scheduled deals are
  handled by the routing change. Do-not-contact merchants are left out.
- **How:** held-out merchants go into routing's `suppressions.csv` as merchant-only rows
  (`source = desk:holdout`), so routing creates no restock task for them. The rep page shows
  "Holdout: don't call" on their cards. Promised callbacks still happen: routing never
  suppresses them.
- **Dates:**
  - The change goes to the review on Wednesday 3 February 2027, after the freeze.
  - Sold-outs from 4 February to 17 March 2027 (6 weeks).
  - First readout (30-day GP): 21 April 2027.
  - 60-day GP readout: 19 May 2027.
  - If there is a second stage (to 28 April): 2 June for 30 days, 30 June for 60 days.

## Analysis (fixed in code before it starts)

- **Main outcome:** 30-day GP after the sold-out, per sold-out, as in the memo.
- **Fixed secondary: 60-day GP.** It's named now, so it isn't chosen after seeing the answer. If
  calls mostly bring GP forward, 30 days flatters them and 60 days won't. The export has no
  60-day GP field yet: it needs a `gp_60d_after_gbp` column from wherever the 30-day figure
  comes from. **Priya:** can you get that?
- **Comparison:** everyone assigned to the call arm against everyone held out, whether or not a
  call happened (intention to treat). Reps calling held-out merchants anyway can't bias it, only
  shrink it. The share of held-out sold-outs with a connected call is reported.
- **Main number:** adjusted for each merchant's mean GP per sold-out in the 180 days before the
  start (band mean if none). On past data the interval is about a quarter narrower.
- **Unadjusted gap** printed next to it, with its own interval, so nobody can say the main number
  was massaged.
- **Interval:** 95% bootstrap, resampling merchants (matches the assignment).
- **Per connected call:** the gap divided by the difference in connected-call share between the
  arms.
- **By band:** reported, but band A is noisy; treat it as secondary.
- **Checks:** restock rate, refunds, held-out merchants running fewer deals afterwards, and the
  reps with the biggest share of the holdout against their share of the call arm. That last one
  is a sanity check, not a test.

## What to expect

Checked on past data with the same assignment and no real holdout. The gap should be about £0,
and it was:

| Sold-outs | Adjusted | Unadjusted |
|---|---|---|
| 6 weeks from 1 Jun 2026 | −£0.29 (−£3.42 to £2.76) | £0.90 (−£2.99 to £4.92) |
| 12 weeks from 4 May 2026 | −£1.20 (−£3.59 to £1.16) | |
| 25 weeks from 2 Mar 2026 | −£0.37 (−£2.60 to £1.74) | |

About a third of sold-outs get a connected call, so ±£3.10 per sold-out is about ±£10 per
connected call after 6 weeks, and about ±£7.50 after 12. In the 6-week window no rep has more
than 8% of the holdout.

## Range now: £2 to £17 per connected call

**Single best estimate today: about £13.** That's the no-schedule figure compared within
merchant size and prior GP (£13.44, `results/restock_analysis.md` section 4), the most
controlled number we have. It's more likely high than low, for the timing reason below.

- **Top, £17:** the cleaned no-schedule figure (£14.79) with some room.
- **Bottom, £2:** if calls mostly bring GP forward, the 30-day gain is mostly timing.
  - Called deals restock about 8 days sooner.
  - A restocked deal earns about £3 to £4 of GP a day while it's live.
  - About 57% of these sold-outs restock.

  8 days × about £3.40 × 57% is about £15, close to the whole gap. So the added value could be
  small. £2 is a judgement that allows for that without saying calls are worth nothing. The
  60-day readout is what tests it.

## Decision rule at the first readout (21 April)

Break-even for a connected call is the rep cost per task divided by the chance the merchant
picks up. **This rests on the rep cost, which is still a placeholder (£25 an hour, £5 a task).**
At that figure it's about £7 (£5 ÷ about 70%). Don't quote £7 until there's a real rep cost.
Whatever figure there is on 21 April goes into the rule.

- If the interval for a connected call lies wholly above or wholly below break-even: stop. The
  answer is enough to decide whether calls pay.
- If it includes break-even: run the planned second stage to 28 April.
- Stop early if merchants complain about not being called (reps can mark it on the page).

## Cost

Held-out sold-outs lose the call's value. At £14.79 per connected call that is about £700 of GP
a week (£100 to £810 across £2 to £17), so about £4,200 for 6 weeks. The true cost is lower,
because routing gives the freed rep time to tasks that were carried over.

## Sign-off

- **Dan:** OK with the cost ("£4k for a real number is cheap", 1 December).
- **Greg:** to be raised at the review on 3 February with its own page
  (`docs/change-request-holdout.md`), not before. His question is the merchants: what makes us
  stop it, and who watches. That page answers it with a weekly protection check
  (`scripts/holdout_check.py`). Held-out merchants also keep Deal Alerts and promised callbacks,
  and get a call if they ask.
- **Priya:** reviewed the design (1 December); her changes are in.

## What it won't tell us

- Precise per-band values, especially band A.
- The value of a call on scheduled deals. The routing change keeps back 20% of those merchants,
  but measures restocks, not GP.
