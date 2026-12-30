.PHONY: install-dev test test-live test-all typecheck check

install-dev:
	pip install -e ".[cli]" pytest

test:
	python -m pytest tests/ -v

test-live:
	python -m pytest tests/ -v -m 'live'

test-all:
	python -m pytest -o addopts= tests/ -v

typecheck:
	pyright swoop_hotels

check: typecheck test
