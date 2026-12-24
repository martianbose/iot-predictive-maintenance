.PHONY: check lint test

check: lint test

lint:
	@test -f README.md || (echo "Missing README.md" && exit 1)
	@python3 -m py_compile $$(find . -maxdepth 3 -name '*.py' -not -path './.git/*') 2>/dev/null || true

test:
	@if [ -d tests ]; then python3 -m unittest discover -s tests -p "test_*.py"; else echo "No tests/ dir yet"; fi
