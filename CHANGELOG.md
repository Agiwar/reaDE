# Changelog

All notable changes to reaDE are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/) with a `0.x` API that may
change between minor versions until 1.0.0.

reaDE is not published to PyPI — install from the git repository:

- The 0.3.0 tag: `uv add "git+https://github.com/Agiwar/reaDE@v0.3.0"`.
  It lacks everything listed under Unreleased.
- `main`, with the unreleased changes:
  `uv add "git+https://github.com/Agiwar/reaDE"`.

Both report version 0.3.0.

## [Unreleased]

Changes on `main` after 0.3.0. Not part of any release or tag yet.

### Added

- `config`: URI-style connection input — a `uri` key on
  `SqliteConfig`, `PostgresConfig`, and `MysqlConfig`, given in the
  config file, as an env override (`READE__POSTGRES__URI`), or in the
  mapping passed to `model_validate`. It expands before validation
  into `host`, `port`, `user`, `password`, and `database` (`database`
  only for SQLite). Plain schemes only — `sqlite`, `postgresql`,
  `mysql`; a driver-qualified scheme such as `postgresql+psycopg`
  raises `ConfigError`. `uri` cannot be mixed with `host`, `port`,
  `user`, `password`, or `database`: setting any of them beside it
  raises `ConfigError`. Query parameters are allowlisted per backend
  to that backend's connection options (below); an unknown,
  duplicated, or also-explicitly-set parameter raises `ConfigError`,
  and SQLite URIs take none. The URI string is not kept: the models
  have no `uri` field, and expansion errors name components and keys,
  never values.
- `db`, `config`: TLS and charset connection options, under each
  driver's own option names — `sslmode`, `sslrootcert`, `sslcert`,
  `sslkey` (libpq) on `PostgresConnector` and `PostgresConfig`;
  `charset`, `ssl_ca`, `ssl_cert`, `ssl_key`, `ssl_verify_cert`,
  `ssl_verify_identity` (pymysql) on `MysqlConnector` and
  `MysqlConfig`. The connectors take them as keyword-only parameters.
  reaDE sets no default for any of them: an unset option is left out
  of the driver call, so the driver decides; an explicit `False` on a
  boolean option is forwarded as a value.

### Changed

- Breaking: protocol members take positional-only parameters, and
  keyword calls to them are not supported. This covers
  `ConnectionInterface.execute`, `ConfigLoader.load`, `Rule.evaluate`,
  and `Dimension.assess`, the same methods on `ConnectionBase` and
  `FileLoaderBase`, and every shipped connector, loader, rule, and
  dimension. Calls that worked on 0.3.0 — `execute(sql, params={...})`,
  `evaluate(connector=...)`, `assess(connector=...)`, `load(path=...)`
  — now raise `TypeError`; callers using keywords must switch to
  positional arguments. Positional calls are unaffected, and
  implementations may name these parameters freely.
- Breaking: `uri_scheme` in `DB_METADATA_REGISTRY` now holds the plain
  scheme — `postgresql` (was `postgresql+psycopg`) and `mysql` (was
  `mysql+pymysql`); `sqlite` is unchanged. A caller that read the
  driver-qualified value must change.

### Fixed

- `db`: the `ImportError` for a missing PostgreSQL or MySQL driver, and
  the `PostgresConnector` and `MysqlConnector` docstrings, no longer
  tell the user to install reaDE from PyPI, where it is not published.
  They give the command for a project that depends on reaDE and the
  command for a clone of the repository.

### Security

- `config`: the `ConfigError` raised by `load_config` when validation
  fails lists field paths and messages only, never input values — a
  secret under a mistyped key cannot appear in the message. The
  chained `ValidationError` (`__cause__`) still holds the values.
- `config`: a YAML file that cannot be parsed no longer puts its content
  in the error. In 0.3.0, the YAML parser's error attached to the
  `ConfigError` can hold the whole file, and the printed traceback can
  show the line with the mistake, a password included. Now the message
  says the file is not valid YAML and gives the line the parser reports,
  if it reports one. The attached error is still a `yaml.YAMLError`, but a
  replacement: it no longer has the parser's reason (`problem`) or its
  position (`problem_mark`). Code that reads those must use the line in
  the message. A YAML value that does not fit its tag, such as `!!int x`,
  now also attaches a `yaml.YAMLError`, not a `ValueError` or `KeyError`.
- `config`: a JSON file that cannot be parsed no longer puts its content
  in the error. In 0.3.0, the JSON parser's error attached to the
  `ConfigError` holds the whole file, passwords included, in `doc`; the
  message and the printed traceback do not show it. Now the message says
  the file is not valid JSON and gives the parser's reason and line, as in
  `not valid JSON: Invalid \escape: line 3`. The attached error is still a
  `json.JSONDecodeError` with the reason (`msg`) and the line (`lineno`),
  but a replacement: `doc` is empty, and `colno` and `pos` are -1, which
  means "not given". Its text no longer gives the column or the character
  number either, so only the line says where the mistake is.

## [0.3.0] — 2026-08-04

Phase 3 — validation and dq.

### Added

- `validation`: `DelayRule` — the newest value in a timestamp column
  is at most `max_delay_seconds` old, measured client-side against
  the client clock in UTC (naive timestamps assumed UTC, aware values
  normalized); an empty table raises `RuleError` — unanswerable is
  not stale; injectable `now=` for deterministic tests.
- `validation`: `NullCountRule` — a column holds at most `max_nulls`
  NULLs (default 0: fully populated); an empty table reports
  `observed=0` — zero rows contain zero NULLs.
- `validation`: the `Rule` protocol — the custom-rule plug-in point;
  anything with `evaluate(connector) -> RuleResult` participates
  structurally, nothing inherits from reaDE.
- `dq`: `FreshnessDimension` and `CompletenessDimension` join
  `VolumeDimension` — freshness over the delay rule; completeness as
  one null-count rule per named column under a uniform threshold,
  outcomes reported in column order.
- `dq`: the `Dimension` protocol — the custom-dimension plug-in
  point; anything with `assess(connector) -> DqResult` participates
  structurally.
- `dq`: `DqReport` — the report shape: overall `passed` plus the
  per-dimension `entries` tuple.
- `dq`: `check(connector, dims=[...]) -> DqReport` — the golden
  path. One entry per dimension in input order: a `DqResult` where
  the dimension measured, or the caught `RuleError` where it could
  not — errored and failed are different types, and the report
  passes only if every dimension measured and passed. Only
  `RuleError` is caught; `SqlError`, `DbError`, and
  `NotConnectedError` propagate unchanged.
- Degenerate inputs raise `DqError`: empty or bare-string `columns`
  on completeness, empty `dims` on `check` — a measurement of
  nothing cannot report.

### Changed

- Breaking (pre-registered; design-review note in PR #36):
  `RuleResult.observed` and `RuleResult.threshold` widen from `int`
  to `float` — count rules keep reporting exact ints (PEP 484
  numeric tower); the annotation now covers durations honestly.

### Security

- The two new packaged templates (`max_timestamp`, `null_count`)
  carry the same identifier guarantee as `row_count`: hostile table
  and column names raise `SqlError` at render — asserted per dialect
  and through the shipped rules; they never reach the database.

## [0.2.0] — 2026-08-02

Phase 2 — sql and data_io.

### Added

- `sql`: the `bind` and `ident` template filters and the `RenderedQuery`
  model — `bind` registers values as bound parameters and emits the
  dialect's PEP 249 placeholder (`:name` for SQLite, `%(name)s` for
  PostgreSQL/MySQL); `ident` allowlists and dialect-quotes identifiers.
- `data_io`: `read_csv` / `write_csv` stream dict rows keyed by header —
  values stay raw strings, ragged rows raise, CSV parse/shape failures
  map to `DataIoError`, `OSError` passes through.
- Machine-checked development gates: public-API snapshot test,
  import-linter layered-dependency contract, 90% coverage floor.

### Changed

- Breaking: `render_template` is rebuilt around the render contract —
  `render_template(template_name, dialect, context=None, /, *,
  search_paths=None) -> RenderedQuery` replaces the Phase-0 signature;
  templates render with `StrictUndefined` and load only from the
  packaged directory plus caller-supplied `search_paths`; missing
  search-path entries fail loud.
- Breaking (pre-registered bundle; design-review note in PR #31):
  `execute()` gains `params: dict[str, Any] | None = None` on
  `ConnectionInterface`, `ConnectionBase`, and all three connectors —
  falsy `params` normalize to `None` at the connector; `db_type` joins
  `ConnectionInterface` as a read-only property; `execute_query` becomes
  `execute_query(connector, sql, params=None)`, carrying bound
  parameters through the SDK, and — like `RowCountRule.evaluate` and
  `VolumeDimension.assess` — now accepts any `ConnectionInterface`
  implementation (was `ConnectionBase[Any]`); `merge_env_overrides`'s
  `environ` becomes keyword-only with a call-time default.
- Database query results stay materialized (`list[tuple]`); the CSV
  reader streams (files are unbounded, query results are not).

### Security

- Identifiers are allowlisted (`[A-Za-z_][A-Za-z0-9_]*`, optional schema
  part) and dialect-quoted; hostile identifiers raise `SqlError`. Bound
  values never appear in SQL text — asserted end-to-end on all three
  dialects, including the built-in `row_count` template.

## [0.1.0] — 2026-07-06

Phase 1 — config and db hardening.

### Added

- `config`: JSON and YAML loaders; `load_config` auto-locate with
  `search_paths`; `READE__<PREFIX>__FIELD` env-var overrides; typed
  pydantic models (`SqliteConfig`, `PostgresConfig`, `MysqlConfig`).
- `db`: PostgreSQL connector on psycopg v3 (`reade[postgres]`) and MySQL
  connector on pymysql (`reade[mysql]`); `reade[all]` installs both.
- `db`: connect-scoped retry — bounded attempts, doubling backoff capped
  at 30s, per-attempt timeout. Statement execution is never retried.
- Integration test suite against dockerized PostgreSQL and MySQL.

### Changed

- Connection pooling deferred by plan amendment: `ping()` plus connect
  retry cover the idle-timeout failure mode; revisit at Phase 4.

### Fixed

- `SqliteConnector.execute()` is durable on file-backed databases: rows
  now survive `close()` (autocommit connection).

## [0.1.0a1] — 2026-06-12

Phase 0 — walking skeleton.

### Added

- Frozen public API surface in `core`: interfaces (Protocols), enums,
  errors, models.
- Thin happy-path implementations across the whole chain
  (`config → db → sql → data_io → validation → dq`) with SQLite as the
  zero-setup backend.
- `examples/end_to_end.py` running the full chain against SQLite.

[0.3.0]: https://github.com/Agiwar/reaDE/releases/tag/v0.3.0
[0.2.0]: https://github.com/Agiwar/reaDE/releases/tag/v0.2.0
[0.1.0]: https://github.com/Agiwar/reaDE/releases/tag/v0.1.0
[0.1.0a1]: https://github.com/Agiwar/reaDE/releases/tag/v0.1.0a1
