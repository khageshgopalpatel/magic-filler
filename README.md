# magic-filler

Generates random working-day timestamps (with occasional non-holiday weekends and random skipped days) across **Jan 1 – Oct 31, 2026** (`+05:30` IST) and supports planning or executing backdated Git commits using those timestamps.

Uses only the Python 3 standard library and `git` — no `pip install` required.

## Repository Contents

- `generate_timestamps.py` — single-file timestamp generator, dry-run planner, and backdated commit runner.
- `commit_messages.txt` — pre-generated list of 571 unique commit messages.
- `planned_commands.sh` — example generated dry-run shell command schedule (note: generated from an earlier run before the density update and references the original laptop's absolute path).
- `README.md` — setup and usage guide (this file).

## Setup on Another Laptop

### 1. Prerequisites

- Python 3
- Git with SSH access to GitHub

### 2. Clone the repository

```bash
git clone git@github.com:khageshgopalpatel/magic-filler.git
cd magic-filler
```

If already cloned, pull the latest changes instead:

```bash
git pull
```

### 3. Configure Git identity

Ensure your Git email matches your GitHub account so commits appear on your profile:

```bash
git config --global user.name "Khagesh Patel"
git config --global user.email "khageshgopalpatel@gmail.com"
```

## Usage

### A. Generate timestamps only

```bash
# Print ISO 8601 timestamps to stdout and summary stats to stderr
python3 generate_timestamps.py --stats

# Reproduce the exact schedule used in the sparse preview
python3 generate_timestamps.py --seed 42 --stats

# Save timestamps as JSON
python3 generate_timestamps.py --format json --output timestamps.json --stats
```

### B. Preview planned git commands (dry run)

Does **not** run any `git` commands and does **not** create or modify `.git/backdate_state.json`.

```bash
# Write the full schedule of planned commands to planned_commands.sh
python3 generate_timestamps.py --plan --stats

# Write to a custom file with a reproducible seed
python3 generate_timestamps.py --plan --seed 42 --output ../my_plan.sh --stats

# Dry-run just the next single commit slot
python3 generate_timestamps.py "feat: your unique commit message"

# Append another dry-run slot to an existing file
python3 generate_timestamps.py "fix: another unique message" --append --output ../my_plan.sh
```

### C. Execute a real backdated commit

Run from the root of the target Git repository (must contain `.git/`):

```bash
python3 /path/to/magic-filler/generate_timestamps.py "feat: your unique commit message" --execute
```

What `--execute` does:

1. Loads `.git/backdate_state.json` (or creates it on the first run using `generate_timestamps()`).
2. Rejects duplicate commit messages (case-insensitive) and exits if all scheduled slots are exhausted.
3. Stages working-directory changes (`git add .`) and unstages the script itself (`git reset -q HEAD -- <script>`).
4. Fails cleanly if no staged changes remain.
5. Commits with `GIT_COMMITTER_DATE` and `--date=<slot>` using `--no-verify`.
6. Increments `index`, records the message in `used_messages`, and saves `.git/backdate_state.json`.

## Configuration

Edit the constants at the top of `generate_timestamps.py` to tune the schedule:

| Constant | Default | Description |
| --- | --- | --- |
| `START_DATE` / `END_DATE` | `2026-01-01` .. `2026-10-31` | Inclusive date range |
| `START_TIME` / `END_TIME` | `09:00:00` .. `23:30:00` | Daily time window (inclusive) |
| `TIMEZONE` | `UTC+05:30` (IST) | Timestamp timezone offset |
| `TIMESTAMP_COUNTS` / `TIMESTAMP_COUNT_WEIGHTS` | `[2, 3, 4, 5]` / `[35, 35, 18, 12]` | Timestamps per active day, weighted toward 2–3 |
| `WEEKEND_INCLUDE_PROB` | `0.12` | Probability of including each non-holiday Saturday/Sunday |
| `SKIP_DAY_PROB` | `0.28` | Probability of skipping a working day |
| `SECOND_CONSECUTIVE_SKIP_PROB` | `0.35` | Probability of skipping a 2nd consecutive working day |
| `MAX_CONSECUTIVE_SKIPS` | `2` | Maximum consecutive skipped working days |
| `PUBLIC_HOLIDAYS` | 14 entries (Jan–Oct 2026) | Always skipped (checked before weekend logic) |

## CLI Reference

| Flag / Arg | Description |
| --- | --- |
| `message` | Optional unique commit message (dry-run by default unless `--execute` is set) |
| `--execute` | Execute the git commit for the next scheduled slot (requires `message`) |
| `--plan` | Write planned commands for all remaining slots without executing them |
| `--append` | Append to the commands output file instead of overwriting it |
| `--seed INT` | Optional random seed for reproducible output |
| `--format {text,json}` | Timestamp format in generator mode (default: `text`) |
| `--output PATH` | Output file path (defaults to `planned_commands.sh` in `--plan`/dry-run mode) |
| `--stats` | Print summary statistics JSON |

## Notes

- **State stays local:** `.git/backdate_state.json` is not tracked or pushed by Git. To continue the same schedule across laptops, copy `.git/backdate_state.json` manually.
- **Avoid staging helper files:** When running `--execute` against a repo with real code, invoke `generate_timestamps.py` from outside that repo (or list helper/output files in `.gitignore`) so `git add .` does not commit them.
- **Regenerating `planned_commands.sh`:** The committed `planned_commands.sh` contains an absolute path from the original machine; regenerate it on a new laptop with `python3 generate_timestamps.py --plan --stats`.
- **Pushing commits:** Run `git push -u origin main` (or `git push` once upstream tracking is set).

