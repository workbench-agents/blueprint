# The dev environment (.caliper/contracts/core.md E2, gate.md C4). The repo's commands run through caliper, not make.
#   make setup   once per clone: points git at .githooks/, and says how to get caliper, which the Claude Code plugin
#                runs at the version .caliper.toml pins. It installs nothing: a caliper installed as a uv tool would
#                come first on the PATH and run one version for every repo.

.PHONY: setup
setup:
	@git config core.hooksPath .githooks || { echo "make setup failed: could not point git at .githooks/" >&2; exit 1; }
	@echo "git: hooks in .githooks/"
	@command -v uv >/dev/null 2>&1 || echo "uv is not installed: install it (https://docs.astral.sh/uv/); the hooks need it"
	@echo "caliper: install the Claude Code plugin (/plugin marketplace add workbench-agents/workbench, then /plugin install caliper@workbench),"
	@echo "         or run the pinned release with uvx --from git+https://github.com/workbench-agents/caliper@caliper--v<pin> caliper"
