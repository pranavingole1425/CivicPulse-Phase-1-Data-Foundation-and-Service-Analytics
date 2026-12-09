# Git Collaboration Workflow – CivicPulse

This guide defines the branch strategy, daily Git workflow, and data-protection rules for the five-role CivicPulse development team at LogicVeda Technologies.

---

## 1. Branch Strategy

| Branch | Purpose | Role Owner |
| :--- | :--- | :--- |
| `main` | Stable, release-ready project baseline | Protected; updated only via reviewed PRs from `develop` |
| `develop` | Integration branch for team milestones | Shared integration; updated via PRs from `feature/*` branches |
| `feature/loader` *(or `feature/ingestion`)* | Monthly CSV ingestion, SHA-256 idempotency, run logs, pipeline entrypoint | Role 1 – Loader |
| `feature/checks` *(or `feature/validation`)* | Pandera/row-level validation, reason codes, PII stripping, quality reports | Role 2 – Checks |
| `feature/warehouse` | Transformation, SLA clocks, Parquet persistence, DuckDB star schema SQL | Role 3 – Warehouse |
| `feature/measures` *(or `feature/analytics`)* | Single-source SQL KPIs, SLA metrics, backlog/ageing, 6h incidents, zone performance | Role 4 – Measures |
| `feature/dashboard` | Streamlit pages, charts, weekly/regulatory & management findings reports | Role 5 – Dashboard & Report |

---

## 2. One-Time Local Git Setup (Per Developer)

Before making your first commit, configure your Git identity:

```bash
git config user.name "Your Full Name"
git config user.email "your.name@logicveda.com"
```

When the remote repository URL is approved by the project mentor/lead, link `origin`:

```bash
git remote add origin <REMOTE_REPOSITORY_URL>
```

Initialize `develop` and the five role branches once an initial commit exists on `main`:

```bash
git checkout -b develop
git push -u origin main develop

# Each role creates its branch from develop:
git checkout -b feature/loader develop     # Role 1 – Loader
git checkout -b feature/checks develop     # Role 2 – Checks
git checkout -b feature/warehouse develop  # Role 3 – Warehouse
git checkout -b feature/measures develop   # Role 4 – Measures
git checkout -b feature/dashboard develop  # Role 5 – Dashboard & Report
```

---

## 3. Creating or Switching to a Feature Branch

Always branch from an up-to-date `develop` branch:

```bash
git checkout develop
git pull origin develop
git checkout -b feature/<topic>   # or git checkout feature/<assigned-branch>
```

---

## 4. Committing Changes Safely

Before running `git add`, always inspect `git status` and `git diff` to verify that **no sensitive data** is staged:

- Never commit `.env` files or API keys/credentials.
- Never commit raw client CSVs (`data/raw/`), Parquet exports, or `.duckdb` database files.
- Never commit consumer names, mobile numbers, addresses, or raw operational logs (`logs/`).

```bash
git status
git add <specific-files>
git commit -m "feat(ingestion): add CSV header schema check"
```

Use concise, conventional commit prefixes (`feat:`, `fix:`, `docs:`, `test:`, `chore:`, `refactor:`).

---

## 5. Pulling the Latest `develop` Branch

Sync your feature branch regularly with `develop` to keep integration conflicts small:

```bash
git checkout develop
git pull origin develop
git checkout feature/<your-branch>
git merge develop
```

Run tests immediately after merging `develop`:

```bash
pytest -v
```

---

## 6. Opening a Pull Request (PR)

1. Ensure local checks pass:
   ```bash
   ruff check src tests scripts dashboard
   python scripts/check_database.py
   pytest -v
   ```
2. Push your feature branch:
   ```bash
   git push -u origin feature/<your-branch>
   ```
3. Open a Pull Request targeting **`develop`** (never directly to `main` during sprint work).
4. Include in the PR description:
   - Summary of changes and module(s) touched.
   - Test results (`pytest` output).
   - Confirmation that no client PII or `.env` files are included.
5. Wait for at least one peer/mentor review and green GitHub Actions CI checks before merging.

---

## 7. Resolving Basic Merge Conflicts

If `git merge develop` reports conflicts:

1. Check which files conflicted:
   ```bash
   git status
   ```
2. Open each conflicted file and locate conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`).
3. Keep the correct combined logic (coordinate with the teammate who modified the shared file, especially in `src/utils/config.py`, `src/database/`, or `requirements.txt`).
4. Remove all conflict markers and verify syntax and tests:
   ```bash
   pytest -v
   ```
5. Stage the resolved files and complete the merge commit:
   ```bash
   git add <resolved-files>
   git commit -m "chore: resolve merge conflict with develop"
   ```
