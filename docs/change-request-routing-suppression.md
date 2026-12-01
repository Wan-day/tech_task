# Change request: stop restock tasks on deals auto-replenish already tops up

For: Greg · Raised at: Wednesday change review · Draft 2 (after Greg's comments)

Hana read the routing diff on 1 December ("read it. small. off by default. tests."). This
page goes to her before Wednesday; her answers on the schedules export and on switching off
are still open (marked **Hana** below).

## What changes

Routing 2.16.0 adds one switch, `suppress_soldout_tasks` in `config/routing.json`, and reads
the list in `input/suppressions.csv`. With the switch on, a sold-out whose deal is on the list
gets no restock task, and the rep's next task moves up. Promised callbacks always stay.

- The switch ships **off**. Deploying 2.16.0 changes nothing: a test checks that output is
  exactly the same as 2.15.0's.
- The list has 1,186 deals (821 merchants). Each is a deal with an auto-replenish schedule
  running on 1 December that keeps running past the freeze.
- **20% of merchants are kept back:** their 315 scheduled deals stay off the list and keep
  their tasks, so we can see what the change did (next section).
- The ask is to deploy 2.16.0 with the list before Monday, then turn the switch on.

## Why

On deals with a running schedule, 96% restock within 30 days without a call. Called deals
restock 100% of the time, with 30-day GP of £23.08 against £22.61 when no one calls. Compared
within size band, a connected call there adds about £1.73 and costs a rep 12 minutes (routing's
planning slot per task; logged talk time averages 8 minutes a task). The change removes about
100 tasks a week (about 20 rep hours). The time goes back to deals with no schedule, where a
connected call adds about £14.79 (same method: `results/restock_analysis.md`, section 3).

## How we'll know it did something

The kept-back merchants are picked by a fixed hash of the merchant id (20%), so they are a fair
comparison. Each week we report:

- **Tasks not created**, and the rep hours that frees.
- **Restocked within 14 days:** suppressed deals against kept-back deals. If the change works as
  intended the two match. On past sold-outs, with nothing suppressed, they came out at 74% and
  71%.

A 10-point drop shows up after about four weeks of sold-outs, so by the end of the freeze.

## How the deals were picked

- **Listed:** the deal has an auto-replenish schedule that started on or before 1 December
  and has no end date or ends after 7 January, and its merchant is not kept back.
- **Left out, 19 deals:** the schedule ends during the freeze. The list can't change during
  the freeze, so these deals would be left with no task and no top-up.
- **Deal Alert merchants left out:** an alert is an email, not a top-up. Among deals with no
  schedule, those that got an alert restocked 58% of the time against 52% for those that
  didn't. Reps still add value there.
- The rule is mine, not a Merchant Ops flag. The source is the schedules export. The sandbox's
  `/automation/schedules` serves the same 2,424 schedules. Neither has a schedule starting after
  4 August 2026, so either none were created since then or both come from an old snapshot.
  **Hana:** which is it? If it's an old snapshot, schedules ended since August are still listed,
  and their deals would sit sold out with no call. The stop check is there to catch that; a
  fresh export before Monday would prevent it.

## Stop condition

**Who watches:** me, every Monday morning from 14 December. I run
`scripts/suppression_check.py`, which reads sold-outs from the sandbox, and post its output to
Greg and Hana in the change thread. The first restock numbers come on 21 December, once
sold-outs from the first week are 14 days old.

**When to stop:** turn the switch off if any of these happen.

- Fewer than 65% of suppressed sold-outs restock within 14 days. The usual rate on scheduled
  deals is 76%.
- Suppressed deals restock more than 10 points less often than kept-back deals, once each group
  has at least 30 sold-outs counted.
- A merchant or rep reports a listed deal stuck sold out because nobody called. Check it the
  same day.

**Who holds the switch:** Merchant Ops (Hana). Proposal: when the check says STOP, Hana sets
the switch to `false` the same day without waiting for a further OK, and Greg is told in the
same thread. Turning off only puts back today's behaviour. **Hana and Greg:** agreed?

## Risk

- **A listed deal stops topping up** (schedule paused or ended since the export, stock
  problem): it sits sold out with no call. The stop check watches for this.
- **Schedules newer than the export** are not listed. Those deals keep their tasks, which is
  today's behaviour, so this costs rep time but no restocks.
- **An override takes over.** `env_overrides.json` beats `routing.json`. Today the overrides file
  has no routing key (Hana confirmed), so `routing.json` is the one place the switch lives. If
  anyone later adds `suppress_soldout_tasks` to the overrides, turning off `routing.json` would
  not roll back. A test fails if the shipped overrides set it. Please keep it out of
  overrides.
- **Bad list file:** if it is missing or unreadable, nothing is suppressed and the run log
  warns. Reps get the full list, never an empty one.

## Rollback

Set `suppress_soldout_tasks` to `false` in `config/routing.json`. Nothing else is needed, and the
list can stay. Values are read at start of run, so the next morning's plan is back to normal.

## Keeping the list current

During the freeze the list is fixed by design. After 7 January it is rebuilt from the
schedules (`scripts/build_suppressions.py`, same keep-back) and brought to each Wednesday review
as a config change, until Merchant Ops decides who owns it.

## Noted, not changed here

`env_overrides.json` still sets the restock priors to 0.46 / 0.43 (set in March "while the
ranking was noisy"). That overrides `priors.json` and flattens the ranking of every restock
task. It is outside this change and is raised for Merchant Ops to look at after the freeze.
