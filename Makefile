BACKEND := backend
PYTHON ?= $(or $(wildcard $(BACKEND)/.venv/bin/python),python3)
DIAGRAMS := docs/assets/diagrams

.DEFAULT_GOAL := help
.PHONY: help setup migrate seed test test-cov test-standalone benchmark-courses lint fmt typecheck frontend-install frontend-build up down logs clean check-compose check-diagrams test-k8s-live

help:
	@printf '  \033[36m%-18s\033[0m %s\n' \
		help 'Show this help' \
		setup 'Create the virtualenv and install backend + frontend dependencies' \
		migrate 'Apply database migrations' \
		seed 'Seed a demo tenant and grade a submission end to end' \
		test 'Run the backend test suite' \
		test-cov 'Run tests with a coverage report' \
		test-standalone 'Run standalone unit tests without Django venv' \
		benchmark-courses 'Run optional offline course grader benchmarks' \
		lint 'Lint the backend' \
		fmt 'Format the backend' \
		typecheck 'Typecheck the frontend' \
		frontend-install 'Install the locked frontend dependencies' \
		frontend-build 'Build the frontend' \
		check-compose 'Validate the Docker configurations without starting services' \
		check-diagrams 'Validate the published diagrams and console service map' \
		test-k8s-live 'Run optional live Kubernetes sandbox smoke test (requires kubectl/cluster)' \
		up 'Start the full stack in Docker' \
		down 'Stop the stack' \
		logs 'Tail the stack logs' \
		clean 'Remove build artefacts and caches'

setup:
	uv venv $(BACKEND)/.venv --python 3.11
	cd $(BACKEND) && VIRTUAL_ENV=.venv uv pip install -r requirements/dev.txt
	$(MAKE) frontend-install

migrate:
	cd $(BACKEND) && .venv/bin/python manage.py migrate

seed:
	cd $(BACKEND) && GRADELLM_SANDBOX_PROVIDER=local .venv/bin/python manage.py seed_demo --evaluate

test:
	cd $(BACKEND) && .venv/bin/python -m pytest

test-cov:
	cd $(BACKEND) && .venv/bin/python -m pytest --cov=gradellm --cov-report=term-missing

test-standalone:
	pytest --noconftest -o addopts="" $(BACKEND)/tests/test_k8s_live_harness.py $(BACKEND)/tests/test_regrade_requests.py $(BACKEND)/tests/test_security_disclosure.py

benchmark-courses:
	cd $(BACKEND) && $(PYTHON) -c "from gradellm.evaluation.course_benchmark import run_course_benchmark; print(run_course_benchmark('all').to_dict())"

lint:
	cd $(BACKEND) && .venv/bin/ruff check gradellm config tests

fmt:
	cd $(BACKEND) && .venv/bin/ruff format gradellm config tests

typecheck:
	cd frontend && npm run typecheck

frontend-install:
	cd frontend && npm ci --no-audit --no-fund

frontend-build:
	cd frontend && npm run build

check-compose:
	./infra/scripts/check-compose.sh

test-k8s-live:
	./infra/scripts/test-k8s-live.sh

check-diagrams:
	$(PYTHON) -c 'import sys; from PIL import Image; [Image.open(f, formats=["PNG"]).load() for f in sys.argv[1:]]' \
		$(addprefix $(DIAGRAMS)/,grade-system.png deployment.png pipeline.png scoring.png) \
		frontend/public/guides/grade-system-overview.png
	$(PYTHON) -c 'from PIL import Image; Image.open("frontend/public/guides/grade-system.webp", formats=["WEBP"]).load()'
	$(PYTHON) -c 'import sys, xml.etree.ElementTree as ET; roots = (ET.parse(f).getroot() for f in sys.argv[1:]); assert all(r.tag == "{http://www.w3.org/2000/svg}svg" and r.get("viewBox") for r in roots)' \
		$(DIAGRAMS)/grade-system.svg docs/assets/branding/gradellm.svg docs/assets/illustrations/evidence-trace.svg \
		frontend/public/guides/grade-system-overview.svg

up:
	docker compose up --build -d

down:
	docker compose down

logs:
	docker compose logs -f api worker-evaluation worker-runner worker-grader worker-general

clean:
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	rm -rf $(BACKEND)/.pytest_cache $(BACKEND)/.ruff_cache frontend/.next
