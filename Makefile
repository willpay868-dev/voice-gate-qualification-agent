# Local workflow helpers. CI (.github/workflows/ci.yml) runs the same checks.
.PHONY: setup test lint security eval demo

setup:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements.txt -r requirements-dev.txt

test:
	.venv/bin/python -m pytest tests/ -q

# Ruff is scoped to the core gate files, which are clean. The wider
# tree (eval_suite.py, tests) carries pre-existing style findings
# (import order, typing style) recorded at packaging time; they are
# not silently rewritten in code that is published as built.
lint:
	.venv/bin/ruff check src/gate_core.py src/graph_port.py src/security_layer.py

security:
	.venv/bin/bandit -q src/gate_core.py src/graph_port.py src/security_layer.py src/resilience.py src/eval_suite.py

eval:
	PYTHONPATH=src .venv/bin/python eval/eval_runner.py

demo:
	PYTHONPATH=src .venv/bin/python src/graph_port.py
