PYTHON ?= python
RUFF ?= ruff
PORT ?= 18000

.PHONY: lint test data-check market customer model-eval reports engine-eval plots gate gate-break docker-build up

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
	$(PYTHON) -m eval.run_gate --break-gate all

docker-build:
	docker build -t upi-merchant-intelligence .

up:
	docker build -t upi-merchant-intelligence .
	docker run --rm -p $(PORT):18000 upi-merchant-intelligence

customer:
	$(PYTHON) scripts/run_customer.py

model-eval:
	$(PYTHON) eval/run_model_eval.py

# Regenerate every report the gate reads (customer model, market + forecast, model comparison).
reports: customer market model-eval

# Measure the harness and the retry loop per answer engine (skips engines that are not configured).
engine-eval:
	$(PYTHON) eval/run_engine_eval.py

# Graphs comparing the models, from the saved reports (needs the dev dependencies).
plots:
	$(PYTHON) scripts/make_plots.py
