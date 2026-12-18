# magic-filler

Generates random working-day timestamps (with occasional non-holiday weekends and random skipped days) across **Jan 1 – Oct 31, 2026** (`+05:30` IST) and supports planning or executing backdated Git commits using those timestamps.

Uses only the Python 3 standard library and `git` — no `pip install` required.

## Repository Contents

- `backfill_commits.py` — standalone single script that reads `commit_messages.txt` and generates/executes **481+ unique empty backdated commits** in one run.
- `generate_timestamps.py` — single-file timestamp generator, dry-run planner, and backdated commit runner (for commits with real file changes).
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

# Write the full schedule using messages from commit_messages.txt
python3 generate_timestamps.py --plan --messages-file commit_messages.txt --seed 42 --output ../my_plan.sh --stats

# Write an exact number of commits to planned_commands.sh
python3 generate_timestamps.py --plan --count 490 --messages-file commit_messages.txt --seed 42 --stats

# Dry-run just the next single commit slot (manual message)
python3 generate_timestamps.py "feat: your unique commit message"

# Dry-run the next unused message from commit_messages.txt
python3 generate_timestamps.py --messages-file commit_messages.txt

# Append another dry-run slot to an existing file
python3 generate_timestamps.py "fix: another unique message" --append --output ../my_plan.sh
```

### C. Execute a real backdated commit

Run from the root of the target Git repository (must contain `.git/`):

```bash
# Option 1: Pass a commit message manually
python3 /path/to/magic-filler/generate_timestamps.py "feat: your unique commit message" --execute

# Option 2: Automatically pick the next unused message from commit_messages.txt
python3 /path/to/magic-filler/generate_timestamps.py --messages-file /path/to/magic-filler/commit_messages.txt --execute
```

What `--execute` does:

1. Loads `.git/backdate_state.json` (or creates it on the first run using `generate_timestamps()`).
2. Uses your positional message (rejecting duplicates case-insensitively), or with `--messages-file`, picks the first unused line not already in `used_messages`. Exits cleanly if all scheduled slots or messages are exhausted.
3. Stages working-directory changes (`git add .`) and unstages the script itself (plus the messages file, if `--messages-file` is passed).
4. Fails cleanly if no staged changes remain.
5. Commits with `GIT_COMMITTER_DATE` and `--date=<slot>` using `--no-verify`.
6. Increments `index`, records the message in `used_messages`, and saves `.git/backdate_state.json`.

### D. Generate 481+ empty backdated commits in one run (`backfill_commits.py`)

`backfill_commits.py` is standalone (does not require `generate_timestamps.py`), reads unique messages from `commit_messages.txt` next to the script by default, resamples until it lands between **481 and 571** commits, and runs in **dry-run mode** unless `--execute` is passed.

```bash
# Preview schedule stats and first/last commits (no git commands executed)
python3 backfill_commits.py

# Reproducible dry run + export exact runnable shell script
python3 backfill_commits.py --seed 42 --output generated_backfill.sh

# Run the generated .sh file directly (stops on first error with -e)
bash -e generated_backfill.sh

# Or execute directly in the current git repo (no intermediate .sh needed)
python3 backfill_commits.py --execute

# Execute in another git repo and push afterward
python3 backfill_commits.py --repo /path/to/repo --execute --push
```

#### `backfill_commits.py` flags

| Flag | Default | Description |
| --- | --- | --- |
| `--messages-file PATH` | `commit_messages.txt` (beside script) | File with unique commit messages (one per line) |
| `--min-commits INT` | `481` | Minimum number of commits to generate (`> 480`) |
| `--max-commits INT` | Unique message count | Maximum number of commits to generate |
| `--seed INT` | Random | Optional seed for reproducible timestamps |
| `--output PATH` | None | Write planned `git commit --allow-empty` commands to a `.sh` file |
| `--repo PATH` | `.` | Target Git repository root for `--execute` |
| `--execute` | Off (dry run) | Create the empty backdated commits in `--repo` |
| `--push` | Off | Run `git push` after `--execute` completes (requires `--execute`) |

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

## `generate_timestamps.py` CLI Reference

| Flag / Arg | Description |
| --- | --- |
| `message` | Optional unique commit message (dry-run by default unless `--execute` is set) |
| `--messages-file PATH` | Read unique commit messages (one per line) and pick unused ones automatically (cannot be combined with positional `message`) |
| `--execute` | Execute the git commit for the next scheduled slot (requires `message` or `--messages-file`) |
| `--plan` | Write planned commands for all remaining slots without executing them |
| `--count INT` | Exact number of commits to write when using `--plan` |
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
- **`planned_commands.sh` vs `generated_backfill.sh`:** The committed `planned_commands.sh` runs `git add .` + `git commit` **without** `--allow-empty`, so commits #2–#571 fail unless code changes between commits. For a `.sh` file you can execute straight through with `bash -e`, generate it with `python3 backfill_commits.py --output generated_backfill.sh` (which uses `--allow-empty`).

