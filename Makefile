# QGIS runs on Windows, the repository lives in WSL: tools/qgis.sh bridges the two.
GEOLEAF ?= $(HOME)/dev/projects/geoleaf-js

.PHONY: check test test-qgis install contract parity
check:
	uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run bandit -q -r geoleaf_studio && uv run pytest -q
test:
	uv run pytest -q
test-qgis:
	bash tools/qgis.sh tests_qgis/run.py
install:
	bash tools/install.sh
contract:
	uv run python tools/sync_contract.py --source $(GEOLEAF)
parity:
	node tools/parity.mjs $(GEOLEAF)
