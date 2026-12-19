
PYTHON ?= python
export PYTHONPATH := src
CONFIG ?= configs/default.yaml

.PHONY: setup test lint check config health
setup:
	$(PYTHON) -m pip install -e '.[dev]'
test:
	$(PYTHON) -m unittest discover -s tests -t . -v
lint:
	$(PYTHON) -m ruff check src tests
config:
	$(PYTHON) -m procure_iq.core.cli validate-config --config $(CONFIG)
check: test config
	$(PYTHON) -m compileall -q src tests
health:
	$(PYTHON) -m uvicorn procure_iq.api.main:app --host 127.0.0.1 --port 8000

.PHONY: data data-smoke
data:
	$(PYTHON) -m procure_iq.core.cli generate-world --config $(CONFIG)
data-smoke:
	$(PYTHON) -m procure_iq.core.cli generate-world --config $(CONFIG) --days 7 --out data/synthetic/smoke-v1

.PHONY: backtest
backtest:
	$(PYTHON) -m procure_iq.core.cli backtest --config $(CONFIG)

.PHONY: features
features:
	$(PYTHON) -m procure_iq.core.cli build-features --config $(CONFIG)

.PHONY: forecasts
forecasts:
	$(PYTHON) -m procure_iq.core.cli train-forecasts --config $(CONFIG)

.PHONY: opportunities
opportunities:
	$(PYTHON) -m procure_iq.core.cli rank-opportunities --config $(CONFIG)

.PHONY: portfolio sweep
portfolio:
	$(PYTHON) -m procure_iq.core.cli optimize-portfolio --config $(CONFIG)

sweep:
	$(PYTHON) -m procure_iq.core.cli budget-sweep --config $(CONFIG)

.PHONY: playbook
playbook:
	$(PYTHON) -m procure_iq.core.cli generate-playbook

.PHONY: live-replay
live-replay:
	$(PYTHON) -m procure_iq.core.cli live-replay --config $(CONFIG)

.PHONY: dashboard
dashboard:
	$(PYTHON) -m uvicorn procure_iq.api.main:app --host 127.0.0.1 --port 8000

.PHONY: event-scout
event-scout:
	$(PYTHON) -m procure_iq.core.cli scout-events
