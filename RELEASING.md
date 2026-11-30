# Releasing Topicovo

Topicovo follows the OVO release rule: work on a branch, open a PR, merge to `main`, tag there, then create the GitHub release. Releases are cut from `main`, never from a long-lived branch.

## 1. Prepare

- [ ] `python3 -m py_compile topicovo/*.py`
- [ ] `python3 -m unittest discover -s tests -v`
- [ ] `printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python3 -m topicovo.mcp`
- [ ] Update `CHANGELOG.md` with the version, date and user-visible changes.
- [ ] Bump the version in `topicovo/__init__.py` and `pyproject.toml`. They must match.
- [ ] Update `docs/feature-status.md` if a capability changed state.
- [ ] Check that `README.md` and `README.zh-CN.md` still describe the shipped behavior.

## 2. Branch and PR

```bash
git checkout -b release/vX.Y.Z
git add <files>
git commit -m "release: vX.Y.Z"
git push -u origin release/vX.Y.Z
```

Open a PR against `main`. The PR description should list:

- what changed for a user;
- what was verified, with the commands;
- what remains unverified or out of scope.

Wait for CI. Merge only when the test workflow is green.

## 3. Tag and release

```bash
git checkout main
git pull --ff-only origin main
git tag -a vX.Y.Z -m "Topicovo vX.Y.Z"
git push origin vX.Y.Z
```

Create the GitHub release from the tag:

```bash
gh release create vX.Y.Z --title "Topicovo vX.Y.Z" --notes-file /tmp/topicovo-release-notes.md
```

Release notes use the same three blocks as the PR: changes, verification, boundaries. Do not describe an internal run as customer adoption.

## 4. After release

- Confirm the release page points at the intended commit.
- If `versions.json` or the OVO website lists Topicovo, update the website in its own repository and merge that PR.
- In the main worktree, run `git merge --ff-only origin/main` so the local checkout is not stale.
- Do not rewrite or delete a published tag. Cut a patch release instead.
