# QGIS runs on Windows, the repository lives in WSL: tools/qgis.sh bridges the two.
GEOLEAF ?= $(HOME)/dev/projects/geoleaf-js
RUN = uv run --frozen
# Qt Linguist tools: neither QGIS nor Ubuntu ships them here. Run apart, never shipped.
QT = uvx --from pyside6-essentials==6.12.1
TS = geoleaf_studio/i18n/geoleaf_studio_fr.ts

.PHONY: hooks check test test-qgis i18n qm install package release demo demo-data contract contract-check engine parity parity-schemas parity-profiles parity-round-trip
hooks:
	uv sync --frozen && $(RUN) pre-commit install
check:
	$(RUN) pre-commit run --all-files
test:
	$(RUN) pytest -q
test-qgis: qm
	$(MAKE) --no-print-directory -j13 test-qgis-server test-qgis-preview test-qgis-forms test-qgis-project test-qgis-symbols test-qgis-icons test-qgis-export test-qgis-window test-qgis-styles test-qgis-reference test-qgis-services test-qgis-opening test-qgis-dates
test-qgis-%:
	bash tools/qgis.sh tests_qgis/run.py test_$*
install: qm
	bash tools/install.sh
package: qm
	$(RUN) python tools/package.py
# The same, refusing what blocks a publication (e-mail, changelog, clean tree).
release: qm
	$(RUN) python tools/package.py --release
# Writes Documents/GeoLeaf-demo on Windows; refuses a folder that is not empty.
demo:
	bash tools/qgis.sh demo/build.py
# Freezes the open data again; seldom needed, the result is versioned.
demo-data:
	uvx --with shapely==2.1.2 python demo/fetch.py
# Collects the texts, then fails while one of them waits for its translation.
i18n:
	mkdir -p $(dir $(TS))
	$(QT) pyside6-lupdate $$(git ls-files 'geoleaf_studio/*.py') -ts $(TS) -locations none -no-obsolete
	! grep -B3 'type="unfinished"' $(TS)
qm:
	$(QT) pyside6-lrelease -silent $(TS) -qm $(TS:.ts=.qm)
contract:
	$(RUN) python tools/sync_contract.py --source $(GEOLEAF)
contract-check:
	$(RUN) python tools/sync_contract.py --source $(GEOLEAF) --check
# Pins what the preview downloads from npm, at the versions of the contract.
engine:
	$(RUN) python -m tools.sync_engine --source $(GEOLEAF)
# The three comparisons at once: they share nothing.
parity:
	$(MAKE) --no-print-directory -j3 parity-schemas parity-profiles parity-round-trip
parity-schemas:
	node tools/parity.mjs $(GEOLEAF)
parity-profiles:
	node tools/parity_profiles.mjs $(GEOLEAF)
parity-round-trip:
	$(RUN) python tools/round_trip.py $(GEOLEAF)
