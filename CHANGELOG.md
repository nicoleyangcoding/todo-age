# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [0.8.0] - 2026-12-17

### Added
- A README recipe for a monthly workflow that keeps one open issue listing the oldest markers, creating it the first time and updating it after that.
- Markdown output ends with "Showing the N oldest of M." when `--limit` hides some markers.

### Fixed
- With `--limit`, the summary in Markdown and JSON output counted only the markers shown. It now counts every match, as the table already did.

## [0.7.0] - 2026-12-12

### Added
- `--format badge` prints the median marker age as JSON for a [shields.io endpoint badge](https://shields.io/badges/endpoint-badge). The README has a workflow that keeps the badge up to date.

## [0.6.0] - 2026-12-06

### Added
- `--since REV` shows only the markers added after a branch, tag or commit, plus uncommitted ones, so a pull request check can list just the TODOs it adds (`todo-age --since origin/main`).

## [0.5.0] - 2026-12-03

### Added
- Optional settings in `pyproject.toml` under `[tool.todo-age]`: `tags` and `exclude`, read from the repository root. `--tags` replaces the configured tags, and `--exclude` adds to the configured excludes. The settings' own lines aren't reported as markers.

## [0.4.0] - 2026-11-19

### Added
- `--by-author` prints one row per person with their marker count, median age and oldest marker, most markers first. It works with every output format and with the usual filters, and `--limit` caps the number of authors.

## [0.3.0] - 2026-11-15

### Added
- Issue references right after a marker, like `TODO(#123)`, `FIXME(dana, #45)` or `TODO #123:`, are picked up. JSON and CSV output get an `issue` field (a new last column in CSV), and Markdown output links the number to the issue when `--repo-url` is set.

## [0.2.0] - 2026-11-05

### Added
- `--exclude PATH` skips files or folders, like `vendor/` or `*.min.js`. Repeat it to exclude several.

## [0.1.0] - 2026-10-29

### Added
- Find TODO, FIXME, HACK and XXX markers with `git grep`, and date each line with `git blame`
- Filters: `--older-than`, `--author`, `--tags`, paths, `--limit`
- Output formats: table, Markdown (with GitHub links), JSON, CSV
- `--fail-if-older-than` for CI
- GitHub Action that writes a report to the job summary
