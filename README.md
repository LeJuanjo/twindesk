# twindesk

**Twin desks: your desktop and your laptop, one workspace.** A [Claude Code](https://claude.com/claude-code) skill that keeps your projects in sync between two computers (for example a Mac and a Windows PC) **automatically**. Set it up once, then forget it: no commands in daily use.

- Normal files travel through a **private GitHub repo** per project.
- Files over 50 MB travel through a **Google Drive folder**, created only for projects that need it.
- Secrets (`.env*`, `*.pem`, `*.key`) are never synced.

## How it works

Two Claude Code hooks (installed once per machine) do the work:

- **Session start**: pulls the latest changes, and copies big files back from Drive.
- **After every reply**: copies new big files to Drive, commits (`Auto-sync from <computer> <date>`), rebases and pushes.

A project takes part only if it has a `.claude-sync` marker file (committed to the repo). Clone the project on your other machine and sync is on there too. Problems never block Claude: they go to `~/.claude/scripts/project-sync.log` and show up as one `project-sync:` line at the next session start.

Sync follows the branch that is checked out (normally `main`). `main` is always fast-forwarded at session start, and a recent branch from your other machine is announced so you can say "continue from `<branch>`".

## Install

Needs: git, Python 3.9+, [GitHub CLI](https://cli.github.com/) (`gh auth login`), Claude Code, and Google Drive for desktop (only for big files).

**The easy way**: open Claude Code and say

> Install the skill from github.com/LeJuanjo/twindesk

**By hand**:

```bash
git clone https://github.com/LeJuanjo/twindesk ~/.claude/skills/twindesk
python3 ~/.claude/skills/twindesk/install.py
```

On Windows (PowerShell): clone to `$env:USERPROFILE\.claude\skills\twindesk` and run `python install.py` (or `py -3 install.py`) from there.

`install.py` adds the two hooks to `~/.claude/settings.json` (your other hooks are kept and a backup is saved) and looks for your Google Drive folder (`--drive-root "<path to My Drive>"` if it can't find it). It is safe to run again. It changes nothing in any project.

### Instructions for Claude

1. Clone `https://github.com/LeJuanjo/twindesk` to `~/.claude/skills/twindesk` (Windows: `%USERPROFILE%\.claude\skills\twindesk`). If the folder exists and is this repo, run `git pull --ff-only` there instead. If it exists and is something else, stop and tell the user.
2. Tell the user in one line: the installer adds two hooks to `~/.claude/settings.json` (backup saved, other hooks kept). Then run `python3 install.py` from the clone (`python` or `py -3` on Windows).
3. Read the output (`OK` / `WARN` lines; exit code 1 is a problem, e.g. `settings.json` is not valid JSON: show the message, never overwrite the file). If it could not find Google Drive, ask where "My Drive" is and re-run with `--drive-root "<path>"`.
4. Tell the user to start a new Claude Code session. Do **not** enable sync on any project unless asked.

## Use

In a project, say "set up sync for this project". Claude first asks whether the project should auto-commit and push after every turn or only auto-pull (pull-only uses `enable --no-auto-commit`; you commit by hand). Then it runs `enable`, which creates a private GitHub repo (it asks first), writes the marker file and does the first push. It also handles a folder that already has a repo, and refuses a public repo unless you pass `--allow-public`. Then it tells you the one command to run on your other machine (`gh repo clone <owner>/<repo>`).

## Limits

- Edit on one machine at a time; simultaneous edits end in a conflict alert (nothing is overwritten).
- Deleting a big file in a project does not delete its Drive copy, and it comes back on the next pull.
- Secrets never sync; move them by hand.
- Do not enable it on a project that already has its own sync hooks or sync job.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/pytest
```

## License

[MIT](LICENSE)
