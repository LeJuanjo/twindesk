---
name: twindesk
description: Use when the user wants a project kept in sync between their Mac and Windows PC automatically. Triggers - "set up sync", "sync this project between my PC and Mac", "enable sync for this project", "install the sync hooks", "why didn't it sync", "check the sync log", "project-sync" alert lines at session start.
---

# twindesk

Keeps projects identical between the user's Mac and Windows PC with **no commands in daily use**. Once set up, user-level hooks do the work:

- **Session start** → pull the latest from the project's private GitHub repo, and copy big files back from Google Drive.
- **After every turn** → commit, rebase, push; files over 50 MB are copied to a Google Drive folder and kept out of git. This part is optional per project (see "Auto-commit or pull-only" below).

Hooks only act in projects that contain a `.claude-sync` marker file, so they are harmless everywhere else.

Run the tool as (use `python` instead of `python3` on Windows):

```bash
python3 ~/.claude/skills/twindesk/scripts/sync_project.py <install|enable>
```

## One-time setup per machine: `install`

1. Ask where Google Drive is on this machine (Mac: usually `~/Library/CloudStorage/GoogleDrive-<email>/My Drive`; Windows: usually `G:\My Drive`). Check the folder exists.
2. Run `install --drive-root "<that path>"`. This adds a SessionStart and a Stop hook to `~/.claude/settings.json`, keeping every other hook, and saves a backup. Tell the user what it changed.
3. If it prints `STOP ... not valid JSON`, show the message and let the user fix the file. Never overwrite it.

Do not run `install` unless the user asked for sync to be set up: it edits their Claude settings.

## One-time setup per project: `enable`

**Always ask first: "Should this project also auto-commit and push after every turn, or only auto-pull?"** Never assume. Do not run `enable` until the user has answered.

- **Auto-commit and push** (the default): run `enable` as described below.
- **Pull-only**: add `--no-auto-commit` to `enable`. This machine then pulls at every session start but never commits or pushes by itself; the user commits and pushes by hand. The choice is stored in the committed `.claude-sync` marker (`"auto_commit": false`), so the other machine follows it too. Pull-only `enable` commits nothing, so tell the user to commit and push `.claude-sync` (plus `.gitignore` and `TWINDESK-SETUP.md`) themselves, or the other machine will not see the project. Changing the choice later: edit `auto_commit` in `.claude-sync` and commit it.

Run from the project folder: `enable` (with `--no-auto-commit` for pull-only). Look at the project first, because it may already have a repo:

- **Already a git repo with a remote (`origin`)**: `enable` just uses it; never create another. In auto-commit mode, run `git status --short` first and tell the user what the first sync will commit (all uncommitted changes), and that every later turn commits and pushes to the current branch. If the project already has its own sync mechanism (its own Claude hooks, a scheduled job, another sync tool), stop and ask: both would run.
- **No remote, and no repo of that name on GitHub**: `enable` says so; **ask the user before** re-running with `--create-repo` (creates a private repo named after the folder).
- **No remote, but a repo with that name already exists on their GitHub**: `enable --create-repo` stops and says so instead of failing. Ask whether it is the same project; if yes, re-run with `--use-existing` (connects the folder to it and merges the folder's files on top; if the same file differs on both sides it stops with a conflict alert and pushes nothing). If it is a different project, ask them to rename the folder.
- **The repo is PUBLIC**: `enable` refuses, because every turn would publish changes. Only re-run with `--allow-public` if the user explicitly says so.

After a successful `enable`, the project folder holds `TWINDESK-SETUP.md` (committed, written only if absent): a paste-ready prompt for Claude Code on the other computer that installs twindesk if needed, clones the project and checks the first pull. Tell the user it exists and that they can also open it on github.com from the other computer.

**Then save it as an artifact** so the user can open it on the other computer (artifacts are private to their account): read `TWINDESK-SETUP.md`, take the text after the `---` line as PROMPT, HTML-escape it, fill `{{NAME}}` (project folder name) and `{{PROMPT}}` in `assets/setup-artifact.html`, and publish it with the artifact tools (call the artifacts `guide` first), title `twindesk: finish <name> on the other computer`. If the project already has such an artifact, publish a new version instead of a second one. Give the user the link. Do this only when `enable` succeeded.

Then relay the printed "On your other machine run: ..." line: that clone is all the second machine needs, because the marker file turns sync on there.

If the project lives inside the Google Drive folder, stop and tell the user to move it: git repos must not live inside Drive. The Drive folder for a project (`ProjectSync/<repo>`) is created only if the project has a file over the size limit; never create Drive folders otherwise.

## Branches

- **Default is `main`** (the repo's default branch). Sync follows whichever branch is checked out: if the user asks for a new branch for some work (`git switch -c <name>`), that branch is auto-committed and pushed after every turn, and `main` is left alone.
- **`main` is always kept current.** At every session start the local `main` is fast-forwarded from GitHub even while a feature branch is checked out. The working tree is not touched.
- **Continuing another machine's branch.** If the session start prints `branch <x> has unmerged work synced from another machine`, tell the user. When they say something like "let's continue from <x>", run `git fetch` then `git switch <x>` (it tracks `origin/<x>` automatically), confirm `git status` is clean, and say that sync now follows `<x>` while `main` keeps updating at session start.
- **Finishing a branch.** Merging back into `main` is the user's call: offer it, never do it unasked.

## Alert lines at session start

A line starting `project-sync:` means the last sync had a problem. Tell the user in plain words and propose a next step. Never resolve silently.

- `conflict with origin/<branch>`: both machines changed the same lines. Show `git status` and `git log --oneline --left-right HEAD...origin/<branch>`, let the user decide how to combine. Do not reset or force-push.
- `still syncing from Google Drive`: the Drive app has not finished downloading. It retries after each turn; suggest waiting a minute.
- `Google Drive folder not configured`: run `install --drive-root <path>`.
- `pull failed (offline?)` / `push failed`: usually no network; work was saved locally and will push next turn.
- `HEAD is detached`: ask the user to check out a branch.

To diagnose "why didn't it sync", read the last 30 lines of `~/.claude/scripts/project-sync.log` (one line per hook run).

## Limits to mention when relevant

- Edit on one machine at a time; simultaneous edits end in a conflict alert.
- Deleting a big file in the project does not delete it from Drive, and it comes back on the next pull.
- `.env`, `*.pem`, `*.key` never sync; the user must move such files by hand.
- Do not enable this on a project that already has its own sync hooks or sync job without removing those first, or both would run.
