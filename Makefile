.PHONY: install install-all check test demo full train api web-install web-check web-dev clean-generated

install:
	python -m pip install -e ".[dev]"

install-all:
	python -m pip install -e ".[ml,warehouse,api,dev]"

check:
	python -m compileall -q simulator warehouse actuarial ml nudge api tests
	python -m unittest discover -s tests -v

test:
	python -m unittest discover -s tests -v

demo:
	python -m simulator.cli --profile demo --output data/demo

full:
	python -m simulator.cli --profile full --output data/full

train:
	python -m ml.train_all --data data/demo --output models/demo

api:
	uvicorn api.app:app --host 0.0.0.0 --port 8080 --reload

web-install:
	npm --prefix web ci

web-check:
	npm --prefix web run lint
	npm --prefix web test

web-dev:
	npm --prefix web run dev -- --host 0.0.0.0

clean-generated:
	python -m simulator.cli --clean-output --output data/demo
