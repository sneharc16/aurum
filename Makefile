.PHONY: install install-all check test demo full train api clean-generated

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

clean-generated:
	python -m simulator.cli --clean-output --output data/demo
