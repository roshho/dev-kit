.DEFAULT_GOAL := verify
.PHONY: verify test security lint-workflows

verify: test

test:
	python3 -m unittest discover -s tests -v

security:
	python3 scripts/kit_security.py

lint-workflows:
	actionlint .github/workflows/*.yml templates/base/.github/workflows/*.yml
