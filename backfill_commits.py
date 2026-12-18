#!/usr/bin/env python3
"""Single self-contained script to generate 480+ unique backdated git commits.

Reads unique commit messages (one per line) from commit_messages.txt, generates
a natural Jan 1 - Oct 31, 2026 schedule (IST +05:30, 09:00-23:30, 2-5 commits
per active day, Indian public holidays skipped, occasional non-holiday weekends,
random working-day skips up to 2 in a row), and guarantees > 480 commits
(481..len(messages)) by resampling until the target range is met.

Safe by default: runs in dry-run mode unless --execute is passed.
Uses only the Python 3 standard library and git.

Examples:
    # Preview summary and stats (no git commands executed)
    python3 backfill_commits.py

    # Save exact planned shell commands to a file for inspection
    python3 backfill_commits.py --seed 42 --output generated_backfill.sh

    # Execute 481+ empty backdated commits in the current git repo
    python3 backfill_commits.py --execute

    # Execute in another repo and push after committing
    python3 backfill_commits.py --repo /path/to/repo --execute --push
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shlex
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

# --- Configuration -----------------------------------------------------------

START_DATE = date(2026, 1, 1)
END_DATE = date(2026, 10, 31)

START_TIME = time(9, 0, 0)
END_TIME = time(23, 30, 0)
TIMEZONE = timezone(timedelta(hours=5, minutes=30))  # IST (+05:30)

# Timestamp counts per active day (min 2, max 5), weighted toward 2-3.
TIMESTAMP_COUNTS = [2, 3, 4, 5]
TIMESTAMP_COUNT_WEIGHTS = [35, 35, 18, 12]

# Probability of including a non-holiday Saturday or Sunday.
WEEKEND_INCLUDE_PROB = 0.12

# Working-day skip probabilities (never more than MAX_CONSECUTIVE_SKIPS in a row).
SKIP_DAY_PROB = 0.28
SECOND_CONSECUTIVE_SKIP_PROB = 0.35
MAX_CONSECUTIVE_SKIPS = 2

DEFAULT_MIN_COMMITS = 481
MAX_SAMPLE_ATTEMPTS = 500
DEFAULT_MESSAGES_FILE = Path(__file__).resolve().parent / "commit_messages.txt"

# 2026 Indian Central Government gazetted holidays (Jan-Oct).
PUBLIC_HOLIDAYS: dict[date, str] = {
    date(2026, 1, 26): "Republic Day",
    date(2026, 3, 4): "Holi",
    date(2026, 3, 21): "Id-ul-Fitr",
    date(2026, 3, 26): "Ram Navami",
    date(2026, 3, 31): "Mahavir Jayanti",
    date(2026, 4, 3): "Good Friday",
    date(2026, 5, 1): "Buddha Purnima",
    date(2026, 5, 27): "Id-ul-Zuha (Bakrid)",
    date(2026, 6, 26): "Muharram",
    date(2026, 8, 15): "Independence Day",
    date(2026, 8, 26): "Milad-un-Nabi",
    date(2026, 9, 4): "Janmashtami",
    date(2026, 10, 2): "Mahatma Gandhi's Birthday",
    date(2026, 10, 20): "Dussehra (Vijayadashami)",
}


def load_unique_messages(path: Path) -> list[str]:
    """Load non-empty, case-insensitively deduplicated commit messages."""
    if not path.is_file():
        print(f"Error: Messages file not found: {path}", file=sys.stderr)
        sys.exit(1)

    seen: set[str] = set()
    messages: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        msg = raw.strip()
        if not msg:
            continue
        key = msg.lower()
        if key not in seen:
            seen.add(key)
            messages.append(msg)

    if not messages:
        print(f"Error: No commit messages found in: {path}", file=sys.stderr)
        sys.exit(1)
    return messages


def generate_day_timestamps(day: date, rng: random.Random) -> list[datetime]:
    """Generate 2-5 unique sorted timestamps for a single day."""
    count = rng.choices(TIMESTAMP_COUNTS, weights=TIMESTAMP_COUNT_WEIGHTS, k=1)[0]
    start_sec = START_TIME.hour * 3600 + START_TIME.minute * 60 + START_TIME.second
    end_sec = END_TIME.hour * 3600 + END_TIME.minute * 60 + END_TIME.second
    chosen_sec = sorted(rng.sample(range(start_sec, end_sec + 1), count))
    base = datetime.combine(day, time(0, 0, 0), tzinfo=TIMEZONE)
    return [base + timedelta(seconds=s) for s in chosen_sec]


def generate_schedule_once(rng: random.Random) -> tuple[list[datetime], dict[str, object]]:
    """Generate one candidate schedule across START_DATE..END_DATE."""
    timestamps: list[datetime] = []
    consecutive_skips = 0
    stats: dict[str, object] = {
        "total_days": 0,
        "weekends_skipped": 0,
        "weekend_days_included": 0,
        "holidays_skipped": 0,
        "working_days": 0,
        "active_days": 0,
        "deliberately_skipped_days": 0,
        "single_skip_runs": 0,
        "double_skip_runs": 0,
        "max_consecutive_skips": 0,
        "count_distribution": {c: 0 for c in TIMESTAMP_COUNTS},
    }

    current = START_DATE
    while current <= END_DATE:
        stats["total_days"] = int(stats["total_days"]) + 1  # type: ignore[arg-type]

        if current in PUBLIC_HOLIDAYS:
            stats["holidays_skipped"] = int(stats["holidays_skipped"]) + 1  # type: ignore[arg-type]
            current += timedelta(days=1)
            continue

        if current.weekday() >= 5:  # Saturday=5, Sunday=6
            if rng.random() < WEEKEND_INCLUDE_PROB:
                day_ts = generate_day_timestamps(current, rng)
                timestamps.extend(day_ts)
                stats["weekend_days_included"] = int(stats["weekend_days_included"]) + 1  # type: ignore[arg-type]
                stats["active_days"] = int(stats["active_days"]) + 1  # type: ignore[arg-type]
                stats["count_distribution"][len(day_ts)] += 1  # type: ignore[index]
            else:
                stats["weekends_skipped"] = int(stats["weekends_skipped"]) + 1  # type: ignore[arg-type]
            current += timedelta(days=1)
            continue

        stats["working_days"] = int(stats["working_days"]) + 1  # type: ignore[arg-type]

        if consecutive_skips == 0:
            should_skip = rng.random() < SKIP_DAY_PROB
        elif consecutive_skips < MAX_CONSECUTIVE_SKIPS:
            should_skip = rng.random() < SECOND_CONSECUTIVE_SKIP_PROB
        else:
            should_skip = False

        if should_skip:
            consecutive_skips += 1
            stats["deliberately_skipped_days"] = int(stats["deliberately_skipped_days"]) + 1  # type: ignore[arg-type]
            if consecutive_skips > int(stats["max_consecutive_skips"]):  # type: ignore[arg-type]
                stats["max_consecutive_skips"] = consecutive_skips
        else:
            if consecutive_skips == 1:
                stats["single_skip_runs"] = int(stats["single_skip_runs"]) + 1  # type: ignore[arg-type]
            elif consecutive_skips == 2:
                stats["double_skip_runs"] = int(stats["double_skip_runs"]) + 1  # type: ignore[arg-type]
            consecutive_skips = 0

            day_ts = generate_day_timestamps(current, rng)
            timestamps.extend(day_ts)
            stats["active_days"] = int(stats["active_days"]) + 1  # type: ignore[arg-type]
            stats["count_distribution"][len(day_ts)] += 1  # type: ignore[index]

        current += timedelta(days=1)

    if consecutive_skips == 1:
        stats["single_skip_runs"] = int(stats["single_skip_runs"]) + 1  # type: ignore[arg-type]
    elif consecutive_skips == 2:
        stats["double_skip_runs"] = int(stats["double_skip_runs"]) + 1  # type: ignore[arg-type]

    stats["total_timestamps"] = len(timestamps)
    return timestamps, stats


def generate_schedule(
    min_commits: int,
    max_commits: int,
    seed: int | None = None,
) -> tuple[list[str], dict[str, object]]:
    """Resample until the schedule contains between min_commits and max_commits slots."""
    if min_commits > max_commits:
        print(
            f"Error: min_commits ({min_commits}) cannot exceed available unique messages ({max_commits}).",
            file=sys.stderr,
        )
        sys.exit(1)

    rng = random.Random(seed)
    for attempt in range(1, MAX_SAMPLE_ATTEMPTS + 1):
        timestamps, stats = generate_schedule_once(rng)
        if min_commits <= len(timestamps) <= max_commits:
            stats["sampling_attempts"] = attempt
            formatted = [ts.strftime("%Y-%m-%d %H:%M:%S %z") for ts in timestamps]
            return formatted, stats

    print(
        f"Error: Could not generate a schedule in [{min_commits}, {max_commits}] "
        f"within {MAX_SAMPLE_ATTEMPTS} attempts. Adjust probabilities or bounds.",
        file=sys.stderr,
    )
    sys.exit(1)


def write_commands_script(output_path: Path, pairs: list[tuple[str, str]]) -> None:
    """Write all planned empty git commit commands to a bash script."""
    lines = [
        "#!/usr/bin/env bash",
        "# Generated backdated empty git commit commands (dry run - NOT executed).",
        f"# Schedule range: {START_DATE.isoformat()}..{END_DATE.isoformat()}",
        f"# Total commits: {len(pairs)}",
        "",
    ]
    total = len(pairs)
    for i, (ts, msg) in enumerate(pairs, start=1):
        lines.append(f"# [{i}/{total}] {ts}")
        lines.append(
            f"GIT_COMMITTER_DATE={shlex.quote(ts)} "
            f"git commit --allow-empty --no-verify --date={shlex.quote(ts)} "
            f"-m {shlex.quote(msg)}"
        )
        lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")


def execute_commits(
    repo: Path,
    pairs: list[tuple[str, str]],
    push: bool = False,
) -> None:
    """Execute empty backdated git commits inside repo (and optionally push)."""
    if not (repo / ".git").is_dir():
        print(f"Error: Not a git repository root: {repo}", file=sys.stderr)
        sys.exit(1)

    total = len(pairs)
    base_env = os.environ.copy()
    for i, (ts, msg) in enumerate(pairs, start=1):
        env = base_env.copy()
        env["GIT_COMMITTER_DATE"] = ts
        subprocess.run(
            [
                "git",
                "commit",
                "--allow-empty",
                "--no-verify",
                f"--date={ts}",
                "-m",
                msg,
            ],
            cwd=repo,
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        if i == 1 or i % 100 == 0 or i == total:
            print(f"Committed [{i}/{total}] {ts} | {msg}")

    if push:
        print("Pushing to origin...")
        subprocess.run(["git", "push"], cwd=repo, check=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate and optionally execute 480+ unique empty backdated git commits "
            "using messages from a text file (one message per line)."
        )
    )
    parser.add_argument(
        "--messages-file",
        type=Path,
        default=DEFAULT_MESSAGES_FILE,
        help=f"Path to commit messages file (default: {DEFAULT_MESSAGES_FILE.name} next to script).",
    )
    parser.add_argument(
        "--min-commits",
        type=int,
        default=DEFAULT_MIN_COMMITS,
        help=f"Minimum number of commits to generate (default: {DEFAULT_MIN_COMMITS}).",
    )
    parser.add_argument(
        "--max-commits",
        type=int,
        default=None,
        help="Optional maximum number of commits (defaults to the number of unique messages in the file).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional random seed for reproducible timestamps.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path to write the planned git commit shell commands.",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path("."),
        help="Target git repository root when using --execute (default: current directory).",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually create the empty backdated git commits in --repo.",
    )
    parser.add_argument(
        "--push",
        action="store_true",
        help="Run `git push` after --execute completes.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.push and not args.execute:
        print("Error: --push can only be used together with --execute.", file=sys.stderr)
        sys.exit(1)

    messages = load_unique_messages(args.messages_file)
    max_commits = len(messages) if args.max_commits is None else min(args.max_commits, len(messages))
    schedule, stats = generate_schedule(
        min_commits=args.min_commits,
        max_commits=max_commits,
        seed=args.seed,
    )

    pairs = list(zip(schedule, messages[: len(schedule)]))
    assert len(pairs) >= args.min_commits
    assert len({m.lower() for _, m in pairs}) == len(pairs)

    if args.output:
        write_commands_script(args.output, pairs)
        print(f"Wrote {len(pairs)} planned commit commands to {args.output}.")

    print(json.dumps(stats, indent=2))
    print(f"First: {pairs[0][0]} | {pairs[0][1]}")
    print(f"Last:  {pairs[-1][0]} | {pairs[-1][1]}")

    if not args.execute:
        print("Dry run complete. No git commits were created. Pass --execute to run.")
        return

    execute_commits(args.repo.resolve(), pairs, push=args.push)
    print(f"Done: created {len(pairs)} unique empty backdated commits in {args.repo.resolve()}.")


if __name__ == "__main__":
    main()

