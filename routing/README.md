# routing

Builds each rep's morning task list from yesterday's sold-outs. Owned by Merchant Ops (Hana day to day). Runs overnight; lists are ready by about 07:00.

```
python3 -m routing.plan input/todays_soldouts.csv
python3 -m unittest discover -s tests     # or: python3 -m pytest
```

## What it does

1. Takes the sold-outs for one rep (`input/todays_soldouts.csv` is yesterday's file for one rep).
2. Creates one restock task per sold-out. It works from that file only. It has no view of anything else that may be happening to the deal.
3. Drops do-not-contact merchants and anything in `suppressed_deal_ids`. Pauses merchants after too many failed attempts.
4. Promised callbacks go first, whatever they are worth. Someone told the merchant we would ring.
5. The rest are ranked by expected GP: `(called - left_alone) x value_30d_gbp`, using the restock priors.
6. Fills the rep's day. Whatever doesn't fit carries over to tomorrow and shows as overdue.

## Config

| File | What's in it |
|---|---|
| `config/routing.json` | Minutes per day, minutes per task, pause threshold, `suppressed_deal_ids`, `suppress_soldout_tasks`, `suppression_file` |
| `priors.json` | Restock priors used for ranking; also the priors for other task types |
| `config/env_overrides.json` | Environment values. Loaded last, on top of the above, and takes precedence (`priors` over `priors.json`, `routing` over `config/routing.json`) |
| `input/suppressions.csv` | Sold-out suppression list: `deal_id`, `merchant_id`, `reason`, `source`, `added_on`. Ships empty |

Notes for anyone changing things:

- All values are read at start of run. There is no hot reload.
- `suppressed_deal_ids` is a plain list of deal ids. A suppressed deal gets no task. Ops use it for deals in dispute or under a manual arrangement.
- Value per task comes from the input file; routing does not compute it.
- The input file's column order matters to the importer, so add columns at the end.

## Sold-out suppression

Agreed in October so reps stop getting tasks that don't need them. Wired in 2.16.0:

- `suppress_soldout_tasks` in `config/routing.json`. Default `false`. This is the one switch. Keep it out of `env_overrides.json`: an override there wins, and switching `routing.json` off would then not roll back (a test checks the shipped overrides don't set it).
- `input/suppressions.csv`, read by `routing/suppressions.py`. A row with a `deal_id` covers that deal; a row with only a `merchant_id` covers the whole merchant. `reason` and `source` are for the audit trail. Ships empty.
- With the switch on, a sold-out whose deal or merchant is listed gets no restock task. **Promised callbacks are never suppressed.** The freed time goes to the next task in rank order.
- A missing file suppresses nothing. A file that can't be read or has a row with no id also suppresses nothing, and the run log says `warning: sold-out suppression skipped: ...`. Reps get today's full list rather than none.
- With the switch on, the run log has one line: `sold-out suppression on: N deals, M merchants`.
- With the switch off, output is exactly 2.15.0's (`tests/test_switch_off.py`, against output captured before the change).

Rolling back: set `suppress_soldout_tasks` to `false`. Nothing else. The file can stay.

## Ops

- Changes go to Wednesday change review, then Merchant Ops deploys. Config changes count as changes.
- Peak change freeze: nothing touches routing or its config until 7 January.
- Version: 2.16.0 (2.16.0 wired sold-out suppression behind the switch, off by default; 2.15.0 added the switch and file, unused)
