# cellframework

A generic Python library for cell-based multi-tenancy (FastAPI, SQLAlchemy). It is meant to be
used by anyone, so nothing in the repo may name a company, customer, product or internal system.

## Commands

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run pytest                      # unit tests; fails below 100% line and branch coverage
docker compose up -d --wait && uv run pytest -m integration --no-cov -W error::ResourceWarning
```

## Keep documentation up to date

Documentation is part of every change, not a follow-up. In the same commit as the code:

- `README.md`: usage, configuration, the layout table, and the "Not included" list.
- `docs/architecture.md`: the diagrams and prose for the request path, pools and bulkheads,
  isolation layers, audit, background work and the layout table. Change the Mermaid diagrams
  when the flow they show changes, and check that names in them still exist in `cells/`.
- `docs/isolation.md`: the table of risks and safeguards, and the list of what the library
  does not cover. A new safeguard gets a row; a new gap gets a bullet.
- `docs/improvements.md`: add an idea or gap when you find one; delete the row when it ships,
  or move it to "Decided against" with the reason.
- `docs/best-practices.md`: operating guidance (secrets, database roles, workers, the
  production checklist and known gaps). Move a gap out of "Known gaps" when you close it.
- `.claude/skills/cellframework-tenancy/SKILL.md`: when a public API used by those rules changes.
- Docstrings on any class or function whose behavior changed.

Before finishing a change, search the docs for the names you renamed or removed
(`grep -rn OldName README.md docs .claude`). A doc that describes behavior the code no longer
has is a bug. Say in the commit message which docs changed.

## Rules

- **Stay generic.** No company, customer or internal product names in code, docs, examples,
  tests, comments, commit messages or package metadata. Use neutral examples (`acme`,
  `globex`, `patients`).
- **Isolation is the point.** A change touching cell or tenant handling needs a test where one
  cell or tenant tries to reach another and is refused, and a line in `docs/isolation.md`.
- **100% line and branch coverage** is enforced in CI. Add tests with the code.
- **Adapters at every boundary.** Anything reaching an external system sits behind a small
  protocol so it can be replaced and faked. Prefer one class per file; tests mirror `cells/`.
- **Fail closed.** No default cell, no default authorizer, no tenant in scope means an error.
- **Secrets and PHI** never go in code, tests, logs or examples. Use fake values.

## Commits

Conventional Commits: `<type>(<scope>): <summary>` with type one of build, ci, docs, feat, fix,
perf, refactor, test; present tense, lower case, no trailing period.
