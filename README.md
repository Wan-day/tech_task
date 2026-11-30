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

## Limits / what I would not trust

-

## What was cut and why

-

## How AI was used

- Claude Code read the brief, summarised it and set up the project skeleton. Sessions are
  exported under `sessions/`.
