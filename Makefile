PYTHON ?= python
RUFF ?= ruff
PORT ?= 18000

.PHONY: lint test data-check market gate gate-break docker-build up

lint:
	$(RUFF) check src tests scripts eval

test:
	$(PYTHON) -m pytest -v

data-check:
	$(PYTHON) scripts/check_data.py

market:
	$(PYTHON) scripts/run_market.py

gate:
	$(PYTHON) -m eval.run_gate
	$(PYTHON) eval/run_rag_eval.py

gate-break:
	$(PYTHON) -m eval.run_gate --break-gate

docker-build:
	docker build -t upi-merchant-intelligence .

up:
	docker build -t upi-merchant-intelligence .
	docker run --rm -p $(PORT):18000 upi-merchant-intelligence

model-eval:
	$(PYTHON) eval/run_model_eval.py