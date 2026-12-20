# The gate. CI and contributors both run `make check`, so there is exactly one
# command to keep green and one place to change what it means.
.PHONY: check check-frontend check-backend check-hosts bench bench-extras dev clean dataset

check: check-frontend check-backend check-hosts

# The optional SDK environment is installed separately. Tests never invoke the paid CLI.
check-hosts:
	node --test infra/*.test.mjs infra/webarena/*.test.mjs
	@if test -x bench/hosts/.venv/bin/python; then \
		cd bench/hosts && .venv/bin/python -m unittest discover -s tests; \
	elif test "$$GITHUB_ACTIONS" = true; then \
		echo 'GitHub Actions requires the host SDK tests.' >&2; exit 1; \
	else \
		echo 'SDK unit tests skipped. Install with cd bench/hosts && uv sync --frozen'; \
	fi

# Test the static report and the offline runner without reading local keys.
check-frontend:
	cd frontend && bun run typecheck && bun test
	bun --no-env-file test ./bench ./infra/workflow.test.js

check-backend:
	cd backend && bun run typecheck && bun test

# One command for a new checkout: private settings file, locked SDKs, then the CLI. Plans only, unless ARGS has --run.
bench:
	@command -v uv >/dev/null || { echo 'uv is required. Install it from https://docs.astral.sh/uv/ and run this again.'; exit 1; }
	@cd bench/hosts && (umask 077 && cp -n .env.example .env 2>/dev/null; true) && uv sync --frozen --quiet \
		&& uv run --frozen python run.py $(ARGS)

# Kept apart from `bench` because only the reuse and native studies need Node and a second Python environment.
bench-extras:
	cd bench/hosts && npm ci --ignore-scripts && sh install-workflow.sh

# The published report needs only the frontend. Never start a paid benchmark implicitly.
dev:
	cd frontend && bun install --frozen-lockfile && bun run dev --hostname 127.0.0.1

# Rebuild the public CSV and its supporting catalogue without provider credentials.
dataset:
	bun --no-env-file frontend/scripts/dataset.ts

clean:
	rm -rf frontend/.next frontend/.open-next
	rm -f frontend/public/preview.png
