# Contributing to Topicovo

Thanks for improving Topicovo. The project is maintained by a small team. We welcome focused fixes, tests and docs. New capabilities should fit the existing product shape, not add a parallel CLI, Skill or MCP behavior.

## 5-minute local check

Python 3.9–3.12. The core runtime uses the standard library only.

```bash
git clone https://github.com/roy-tong/Topicovo.git
cd Topicovo
python3 -m py_compile topicovo/*.py
python3 -m unittest discover -s tests -v
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python3 -m topicovo.mcp
```

Optional editable install:

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[extract,dedupe,zh]"
.venv/bin/topicovo --version
```

## What to change where

- **One behavior, three surfaces.** A new capability goes into `topicovo/`, then is exposed by CLI, MCP and Skill together. Do not duplicate logic in the Skill.
- **Data contract is fixed.** All sources map to the `topicovo/1` fields in `topicovo/normalize.py`. Source-specific signals go into `native`. Update `skills/topicovo/references/schema.md` when the contract changes.
- **Task-driven only.** No cron, daemon, background watcher or web UI. A run is one explicit task.
- **Source adapters fail soft.** One source error is a warning in `run.json`; it must not kill the run.
- **Human gates stay human.** Task card, topic, outline and final draft require explicit confirmation. Evidence gaps stay visible in coverage and review.

## Pull request checklist

- [ ] `python3 -m py_compile topicovo/*.py` passes.
- [ ] `python3 -m unittest discover -s tests -v` passes.
- [ ] New behavior has a test, or the PR explains why a test is not practical.
- [ ] Docs and `AGENTS.md` are updated when a command, field or gate changes.
- [ ] No secrets, account-level feed URLs, cookies or personal data in the diff.
- [ ] The diff does not include generated runs, databases, `__pycache__` or local config.

## AI-assisted contributions

AI-assisted code is welcome when a human has reviewed it and can explain the change. Do not paste raw model output as a PR description. If an agent wrote most of the patch, say so and list what you verified. Maintainers may close PRs that add unrequested abstractions, duplicate behavior across surfaces, or tests that assert nothing.

## Reporting bugs

Open an issue with:

- the command or MCP tool you ran;
- the version (`topicovo --version`);
- expected vs actual behavior;
- a minimal reproduction with synthetic inputs.

Do not paste private article text, credentials or platform cookies. If the report involves a security boundary, follow [SECURITY.md](SECURITY.md) instead.

## License

By contributing, you agree that your contribution is licensed under the MIT License.
