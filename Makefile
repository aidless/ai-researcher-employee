.PHONY: check eval test

# Offline after installing requirements.txt. CLI subprocesses use PyYAML.
check:
	python3 eval/check_claims.py

# Keep the existing pytest gate before running acceptance cases.
eval: test
	python3 eval/run_cases.py

# Optional. Requires pytest, which `make check` does not import.
test:
	python3 -m pytest tests/ -q
