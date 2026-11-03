# Contributing

## Setup

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

## Checks

```bash
uv run ruff check . && uv run ruff format --check .
uv run pytest
```

`pytest` skips the integration tests and fails below **100% line and branch coverage**. A change
that adds code adds the tests that cover it.

## Integration tests

They run against real MySQL, PostgreSQL, Elasticsearch and ElasticMQ (an SQS stand-in):

```bash
docker compose up -d --wait
uv run pytest -m integration --no-cov -W error::ResourceWarning
docker compose down
```

## Conventions

- One class per file; the filename mirrors the class and `tests/` mirrors `cells/`.
- Anything that reaches an external system sits behind a small adapter, so tests use a fake.
- Isolation is the point of this library. A change that touches cell or tenant handling needs a
  test where one cell or tenant tries to reach another and is refused. See `docs/isolation.md`.
- Commit messages follow Conventional Commits: `<type>(<scope>): <summary>`.
- Documentation is part of the change. When behavior, a public name or the layout changes,
  update `README.md`, `docs/architecture.md` and `docs/isolation.md` in the same commit.
