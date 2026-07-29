# Shared Library

Python code used by more than one project.

| Module | Purpose |
|---|---|
| `parameters.py` | Typed access to `docs/business/parameters.md`. **Never hardcode a business figure — import it from here** |
| `db.py` | DuckDB and PostgreSQL connections from environment variables |
| `io.py` | Parquet read and write helpers with the standard audit columns |
| `dates.py` | Fiscal calendar, ISO weeks, period comparison helpers |

Adding a module means it is genuinely shared. Single-project code stays in the project.
