# Projects

One folder per EATP project, created when the project starts.

Mandatory structure — defined in `docs/governance/methodology.md`:

```text
projects/EATP-0XX/
  README.md            Use templates/project-readme.md
  pyproject.toml       Only if the project has its own Python dependencies
  src/                 Source code
  sql/                 DDL and queries
  tests/               Tests
  notebooks/           Exploration only, never a deliverable
  outputs/             Generated artefacts, gitignored
  docs/                Project-specific documentation only
```

Shared code belongs in `bramvel_platform/lib/`, not here. dbt models belong in
`bramvel_platform/transform/`, not here — only the project's own code lives in this folder.

Project status lives in `roadmap/ROADMAP.md`, never in a project README.
