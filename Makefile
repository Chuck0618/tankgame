PYTHON ?= python3

.PHONY: test unit integration run

unit:
	$(PYTHON) -m unittest discover -s tests -p 'test_*.py' -v

integration:
	$(PYTHON) tests/integration.py

test: unit integration

run:
	PYTHON=$(PYTHON) bash run.sh
