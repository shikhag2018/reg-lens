uv add requests
uv export --format requirements-txt --no-hashes -o requirements.txt

uv sync --locked

• --locked: Errors out if uv.lock doesn't match your project configuration (like pyproject.toml), making it ideal for CI pipelines.
• --frozen (contrast): Uses uv.lock as-is without checking if it's up to date, so it won't fail on a stale lockfile.

uv lock --check: Checks if uv.lock is current and exits non-zero if it needs updating, without modifying files or syncing the environment.# reg-lens
