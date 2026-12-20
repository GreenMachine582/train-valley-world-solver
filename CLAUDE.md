# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

Train Valley World Solver (package `tvw_solver`): a Python system that perceives a level of the Windows game Train
Valley World, models it, plans a solution against explicit criteria, acts in the game and verifies the result. It is
at the bootstrap stage: the game's mechanics are not yet verified. The design is in
[docs/architecture.md](docs/architecture.md); open work and phases are in [tasks.toml](tasks.toml), rendered into
[TODO.md](TODO.md).

## Operating rules

[AGENTS.md](AGENTS.md) holds the operating rules, engineering expectations, module boundaries and definition of done.
Read it first and follow it. Above all: never invent game mechanics, hotkeys, coordinates or scoring rules (rule 1),
and never report a level as solved without the game's own evidence (rule 9).

## repo-kit

The repo is set up by [repo-kit](https://github.com/GreenMachine582/repo-kit) from
[.repo-kit.toml](.repo-kit.toml) (profile `main-only`: `main` is the only long-lived branch and every PR's base).
`rk sync` owns the managed files and blocks listed in `.repo-kit.lock`: change `.repo-kit.toml` or repo-kit, not
those files. Branches, PRs and releases are in [CONTRIBUTING.md](CONTRIBUTING.md); review rules in
[REVIEW.md](REVIEW.md).

## Commands

```bash
uv venv && uv pip install -e ".[dev]"
.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check . && .venv/Scripts/mypy
.venv/Scripts/pytest
rk sync --check && rk tasks check
```

On Linux and macOS the tools are in `.venv/bin/`. `.venv` belongs to one machine: never keep it in a synced folder
such as OneDrive.

## Agent workflow

For every Claude session or subagent working on a branch here:

- **Worktree:** start with `rk wt start <type/desc> --no-setup` (or `--task <id>`) from the main checkout, then work
  only in the printed worktree. Build its venv with `uv venv` and
  `uv pip install --python .venv/Scripts/python.exe -e ".[dev]"`: a plain `uv pip install` follows `VIRTUAL_ENV`,
  which may point at another checkout.
- **Scratch files:** agents running in parallel share one scratch folder, so name temporary files after the branch
  (`msg-feat-x.txt`, not `msg.txt`).
- **Editing:** use the editor tools, not shell heredocs, for file content.
- **Before each commit:** `ruff check`, `ruff format --check`, `mypy`, `pytest`, `rk sync --check` and
  `rk tasks check` must pass. Check exit codes directly: `cmd | tail && git commit` hides a failure behind the pipe.
- **Commit and PR:** Conventional Commits; check them with `rk check commits origin/main..HEAD`. PR titles are
  plain sentences, not conventional. Open a draft PR to `main`, read the check results, and mark it ready
  (`gh pr ready`) once CI is green. Merge only: never rebase or force-push. The user merges.
- **tasks.toml and TODO.md:** work is `tasks.toml`, and `TODO.md` is rendered from it. Workers leave both alone.
  The lead marks tasks done after the PRs merge and runs `rk tasks render`.
- **Credentials:** never read age keys, `.pem` files, the repo-kit user config or decrypted credentials. Never run
  `rk configure`, `rk github apply`, `rk secrets` or `rk bootstrap`: those are the owner's.
- **Live game:** automation against the running game needs a safe failure mode and evidence of the expected state
  transition (AGENTS.md, definition of done). Pause rather than guess.
