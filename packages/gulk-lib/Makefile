COVERAGE_MIN = 97

test:
	uv run pytest

coverage:
	uv run pytest --cov --cov-report=term-missing --cov-fail-under=$(COVERAGE_MIN)

update-snapshots:
	uv run pytest --inline-snapshot=create,trim

check:
	uv run pyrefly check
	uv run ruff check
	uv run pyright

watch:
	watchexec -e py -- make check "&&" make update-snapshots

.PHONY: test coverage check watch update-snapshots
