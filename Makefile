.PHONY: docs corpus bench bump-minor bump-major

docs:
	uv run --with 'mkdocs-material[imaging]' mkdocs serve --livereload

corpus:
	uv run --no-project scripts/sync_corpus.py

# Compares the working tree with BASE, a Git ref that runs with the current dependencies (0.6.0 or later).
# CORPUS=1 also times the repositories of `make corpus`.
BASE = main
bench:
	uv run --isolated --no-dev --python 3.13 scripts/bench.py $(if $(CORPUS),--corpus) $(BASE)

define commit-tag-push
	git add . && git commit -s
	git tag $$(uv version --short)
	@git show HEAD
	@read -p "Push to remote? [y/N] " confirm && [ "$$confirm" = "y" ] && git push && git push origin $$(uv version --short) || echo "Skipped push."
endef

bump-minor:
	uv version --bump minor
	$(commit-tag-push)

bump-major:
	uv version --bump major
	$(commit-tag-push)
