# Contributing

## Git Flow

| Branch | Purpose |
| --- | --- |
| `main` | Released versions only; every release is tagged (`v1.2.0`) |
| `develop` | Integration branch for the next release |
| `feature/OFW-<topic>` | One piece of work, branched from `develop`, merged back with `--no-ff` |
| `release/x.y.z` | Final checks, version bump, changelog; merged to `main` and back to `develop` |
| `hotfix/x.y.z` | Urgent fix branched from `main`, merged to `main` and `develop` |

Commit messages: `type(scope): summary` with `type` one of `feat`, `fix`, `docs`, `test`, `refactor`, `chore`.
Use the Jira issue key in the branch name when there is one (for example `feature/OFW-12-cross-concept-metrics`).

## Before opening a merge request

```
pip install -r requirements-dev.txt
python -m pytest -v
python test_mcp_client.py
```
