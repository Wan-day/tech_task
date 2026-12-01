# Change request: stop restock tasks on deals auto-replenish already tops up

For: Greg · Raised at: Wednesday change review · Reviewed by: Hana (Merchant Ops) · Draft

## What changes

Routing 2.16.0 adds one switch, `suppress_soldout_tasks` in `config/routing.json`, and reads
the list in `input/suppressions.csv`. With the switch on, a sold-out whose deal is on the list
gets no restock task, and the rep's next task moves up. Promised callbacks always stay.

- The switch ships **off**. Deploying 2.16.0 changes nothing: a test checks that output is
  exactly the same as 2.15.0's.
- The list has 1,501 deals (1,034 merchants). Each is a deal with an auto-replenish schedule
  running on 1 December that keeps running past the freeze.
- The ask is to deploy 2.16.0 with the list before Monday, then turn the switch on.

## Why

On deals with a running schedule, 96% restock within 30 days without a call. Called deals
restock 100% of the time, with 30-day GP of £23.08 against £22.61 when no one calls. Compared
within size band, a connected call there adds about £1.73 and costs a rep 12 minutes (routing's
planning slot per task; logged talk time averages 8 minutes a task). That is about 125 tasks a
week. The time goes back to deals with no schedule, where a connected call adds about £14.79
(same method: `results/restock_analysis.md`, section 3).

## How the deals were picked

- **Listed:** the deal has an auto-replenish schedule that started on or before 1 December
  and has no end date or ends after 7 January.
- **Left out, 19 deals:** the schedule ends during the freeze. The list can't change during
  the freeze, so these deals would be left with no task and no top-up.
- **Deal Alert merchants left out:** an alert is an email, not a top-up. Among deals with no
  schedule, those that got an alert restocked 58% of the time against 52% for those that
  didn't. Reps still add value there.
- The rule is mine, not a Merchant Ops flag. The source is the schedules export. The sandbox's
  `/automation/schedules` serves the same 2,424 schedules with the same end dates, and builds
  the same 1,501-deal list. Neither has a schedule starting after 4 August 2026, so either none
  were created since then or both come from the same old snapshot. Merchant Ops, which?

## Risk

- **A listed deal stops topping up** (schedule paused or ended since the export, stock
  problem): it sits sold out with no call. This is what the stop condition watches for.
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

## Stop condition

Check weekly from the run log and sold-out data. Turn the switch off if either happens:

- Of suppressed sold-outs at least 14 days old, **fewer than 65% have restocked**. The usual
  rate on scheduled deals is 76% (54% within 7 days, 96% within 30). At about 125 a week, a
  drop to 65% is clear after two weeks.
- A merchant or rep reports a listed deal stuck sold out because nobody called. Check it the
  same day.

## Keeping the list current

During the freeze the list is fixed by design. After 7 January it is rebuilt from the
schedules (`scripts/build_suppressions.py`) and brought to each Wednesday review as a config
change, until Merchant Ops decides who owns it.

## Noted, not changed here

`env_overrides.json` still sets the restock priors to 0.46 / 0.43 (set in March "while the
ranking was noisy"). That overrides `priors.json` and flattens the ranking of every restock
task. It is outside this change and is raised for Merchant Ops to look at after the freeze.
