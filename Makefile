.PHONY: install check test demo full clean-generated

install:
	python -m pip install -e ".[dev]"

check:
	python -m compileall -q simulator warehouse tests
	python -m unittest discover -s tests -v

test:
	python -m unittest discover -s tests -v

demo:
	python -m simulator.cli --profile demo --output data/demo

full:
	python -m simulator.cli --profile full --output data/full

clean-generated:
	python -m simulator.cli --clean-output --output data/demo
