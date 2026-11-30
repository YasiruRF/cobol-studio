# CLAUDE.md

@AGENTS.md

## Claude Code specifics

- Shared settings in `.claude/settings.json` deny dangerous git and secret access. **Don't edit them or work around them** (e.g. through scripts, aliases or `bash -c`). If a rule blocks you, stop and tell your human.
- `.claude/hooks/guard.py` blocks commits and pushes on `main` and any `--no-verify`. If it fires, create a feature branch. Don't retry another way.
- Personal settings go in `.claude/settings.local.json` and `CLAUDE.local.md` (both gitignored). Never loosen the shared deny rules there.
- Use `make` targets rather than ad-hoc commands so results match CI.
- Before opening a PR: `make check`, then fill **every** section of `.github/pull_request_template.md`. Don't delete sections; write "N/A" with a reason.
- Commit trailer: `Co-Authored-By: Claude <noreply@anthropic.com>`.
- Area rules: `backend/cobolstudio/core/CLAUDE.md`, `backend/cobolstudio/edgecase/CLAUDE.md`, `backend/cobolstudio/ai/CLAUDE.md`, `backend/cobolstudio/api/CLAUDE.md`, `web/CLAUDE.md`.
