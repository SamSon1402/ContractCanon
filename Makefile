.PHONY: install test eval lint typecheck serve demo

install:
	pip install -e ".[dev]"

test:
	pytest

eval:              ## offline, deterministic accuracy report over the golden set
	python -m contractcanon.cli eval

lint:
	ruff check src tests

typecheck:
	mypy src

serve:
	uvicorn contractcanon.api:app --reload --port 8080

demo:              ## extract one bundled contract end-to-end
	python -m contractcanon.cli extract data/contracts/geodis.txt
