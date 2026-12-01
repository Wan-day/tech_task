# AGENTS.md


## Project

This repo is a time-boxed case study (about 3 hours of work inside a 48-hour window): a small tool for a sales team at a made-up Groupon UK, built around today's sold-out deals.

It covers:
- A mobile-usable web page for sales reps: today's sold-out deals, one suggested action per deal, and a form for the rep to add merchant notes.
- An LLM pass over messy free text (rep notes, merchant emails, reviews, refund reasons) that flags merchants, each flag backed by a quote from the source text.
- The money logic behind the suggested actions, in code with tests.
- A change to the team's routing service that can be switched on and off safely.
- Written outputs: measurement plan with one number for the VP, a 3-line VP summary, and a one-page change request for the routing owner.

There is more work than fits on purpose. Cutting scope is expected; every cut is recorded with its reason.

The team data comes from a sandbox API. The LLM key has a hard cap of USD 20 for the whole product.


## Layout

- `src/desk/`: the app. `app.py` holds routes only; business logic goes in its own module (`money.py`, flagging, sandbox client). `config.py` reads settings from the environment. Templates in `src/desk/templates/`.
- `tests/`: pytest suite. `tests/fixtures/` holds fake sandbox and LLM data so tests run offline.
- `routing/`: Merchant Ops' routing service (v2.15.0), imported unmodified. Keeps its own style and `unittest` tests; excluded from our ruff/mypy, but `make test` runs its tests.
- `sessions/`: local only, gitignored. Exported AI sessions are handed in separately, not in the repo.
- Not committed: `data-pack/` (raw CSVs) and `desk_docs/` (the brief), both from the Desk; `.env` (keys).

## Conventions

- Language and version: Python 3.14 with type hints. Dependencies managed with uv.
- Error handling rule: return errors, do not throw across module boundaries.
- Naming and style: follow ruff and mypy (the configs in pyproject.toml).
- Match the style of the file you are editing over any general preference.
- Spec before code: each feature starts as a few lines under "Decisions" in README.md, then a test, then the code.
- Add or update a test for every behavior change.
- Money: integer pence or `Decimal` only, never floats. Every amount carries its currency. Rounding rules are written down in `money.py` and tested.
- Business logic (money, flagging, routing) lives in its own module, never in routes or templates.
- The page must work on a phone: mobile-first layout, readable without zooming, no horizontal scroll.
- Sandbox API and LLM failures (timeout, rate limit, bad response) must produce an error result shown to the user, never a crash.
- LLM output is untrusted data:
  - Parse it defensively; malformed output becomes an error result.
  - Every flag carries a quote that must appear word for word in the source text, checked in code. A flag whose quote is not found is dropped and logged.
  - Flags are checked against what the team says; disagreements are shown, not hidden.
- LLM spend: cache every call by input hash, log the cost of each call, and stop making new calls at USD 15 so the product never reaches the USD 20 cap.
- Feature flags default to off. With the routing flag off, behavior must be exactly what it was before the change, and a test proves it.
- One command runs the app (`make run`); `make test` runs ruff, mypy and pytest.

## Recording decisions

README.md keeps these sections current as work happens, not at the end:
- How to run
- What it does
- Decisions (one or two lines each, with the reason)
- Limits / what I would not trust
- What was cut and why
- How AI was used

## Agent workflow

- When creating subagents for coding tasks, give them just enough context to complete the task.
- Each distinct change is recorded in its own commit. The commit history is part of what is reviewed, so keep it small and readable.
- When working on a specific deliverable, use its own feature branch.
- The agent does not merge or push to `main`; the user reviews each branch and merges it.

## Boundaries

Always:
- Read a file before you edit it.
- Keep changes to what the task asks for; mention other problems you notice instead of fixing them.
- Run `make test` before calling a task done.
- Keep the tests runnable offline with no `.env` present: fake the sandbox client and the LLM wrapper with `tests/fixtures/`.

Ask first:
- Adding a dependency.
- Changing a route the page uses, the database schema, or the routing service's interface.
- Any call to the real LLM (it spends the capped budget).
- Deleting files.

Never:
- Commit secrets, or read `.env` files or key files (sandbox API key, LLM key).
- Call the sandbox API or the LLM from tests.
- Use code, data or text from a current or past employer (this includes Outlier AI and Homo Developus).
- Put personal data in the repo (email, phone, home paths, keys).
- Bind the server to all interfaces by default. `make run` binds to 127.0.0.1; phone testing on the LAN uses a separate, explicit target.
- Push to `main`, force-push, or rewrite history.
- Edit generated files: `.venv/, *.lock, __pycache__/, cache/`. Change the generator instead.
