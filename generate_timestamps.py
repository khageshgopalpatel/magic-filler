#!/usr/bin/env python3
"""Generate random working-day timestamps (Jan-Oct 2026) and backdated git commits.

Rules:
- Usually skips Saturdays and Sundays, occasionally including them
  (controlled by WEEKEND_INCLUDE_PROB), and always skips listed public holidays.
- Deliberately skips some working days, occasionally 2 consecutive working
  days, but never more than 2 consecutive working days in a row.
- For each active day, generates 2 to 5 unique, sorted timestamps (weighted
  toward 2-3) between 09:00:00 and 23:30:00 inclusive.
- Uses only the Python standard library.

Modes:
- No commit message: prints generated ISO 8601 timestamps (or writes to --output).
- --plan: writes the full schedule of planned git commands to a file without
  running them.
- "<commit message>": dry-run by default; writes the exact git commands for the
  next scheduled slot to a file without running them.
- "<commit message>" --execute: stages changes and runs the backdated commit,
  persisting progress in .git/backdate_state.json.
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

# Probability of including a Saturday or Sunday (non-holiday).
WEEKEND_INCLUDE_PROB = 0.12

# Probability of skipping a working day when the previous working day was active.
SKIP_DAY_PROB = 0.28
# Probability of skipping a 2nd consecutive working day (never exceeds 2).
SECOND_CONSECUTIVE_SKIP_PROB = 0.35
MAX_CONSECUTIVE_SKIPS = 2

# Backdated commit defaults.
STATE_FILE = Path(".git") / "backdate_state.json"
DEFAULT_COMMANDS_FILE = Path("planned_commands.sh")
SCRIPT_PATH = os.path.normpath(__file__)

# 2026 Indian Central Government gazetted holidays (Jan-Oct).
# Edit this dictionary to match your country/region.
# Note: Islamic holiday dates are tentative and subject to moon sighting.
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


def generate_day_timestamps(day: date, rng: random.Random) -> list[datetime]:
    """Generate 2-5 unique sorted timestamps for a single day."""
    count = rng.choices(TIMESTAMP_COUNTS, weights=TIMESTAMP_COUNT_WEIGHTS, k=1)[0]

    start_seconds = (
        START_TIME.hour * 3600 + START_TIME.minute * 60 + START_TIME.second
    )
    end_seconds = END_TIME.hour * 3600 + END_TIME.minute * 60 + END_TIME.second

    chosen_seconds = sorted(rng.sample(range(start_seconds, end_seconds + 1), count))
    base = datetime.combine(day, time(0, 0, 0), tzinfo=TIMEZONE)
    return [base + timedelta(seconds=s) for s in chosen_seconds]


def generate_timestamps(
    start_date: date = START_DATE,
    end_date: date = END_DATE,
    holidays: dict[date, str] | None = None,
    seed: int | None = None,
) -> tuple[list[datetime], dict[str, object]]:
    """Generate timestamps across the date range and return (timestamps, stats)."""
    if holidays is None:
        holidays = PUBLIC_HOLIDAYS

    rng = random.Random(seed)
    timestamps: list[datetime] = []

    consecutive_skips = 0
    stats = {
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

    current = start_date
    while current <= end_date:
        stats["total_days"] += 1

        if current in holidays:
            stats["holidays_skipped"] += 1
            current += timedelta(days=1)
            continue

        if current.weekday() >= 5:  # Saturday=5, Sunday=6
            if rng.random() < WEEKEND_INCLUDE_PROB:
                day_ts = generate_day_timestamps(current, rng)
                timestamps.extend(day_ts)
                stats["weekend_days_included"] += 1
                stats["active_days"] += 1
                stats["count_distribution"][len(day_ts)] += 1
            else:
                stats["weekends_skipped"] += 1
            current += timedelta(days=1)
            continue

        stats["working_days"] += 1

        should_skip = False
        if consecutive_skips == 0:
            should_skip = rng.random() < SKIP_DAY_PROB
        elif consecutive_skips < MAX_CONSECUTIVE_SKIPS:
            should_skip = rng.random() < SECOND_CONSECUTIVE_SKIP_PROB
        else:
            should_skip = False

        if should_skip:
            consecutive_skips += 1
            stats["deliberately_skipped_days"] += 1
            if consecutive_skips > stats["max_consecutive_skips"]:
                stats["max_consecutive_skips"] = consecutive_skips
        else:
            if consecutive_skips == 1:
                stats["single_skip_runs"] += 1
            elif consecutive_skips == 2:
                stats["double_skip_runs"] += 1
            consecutive_skips = 0

            day_ts = generate_day_timestamps(current, rng)
            timestamps.extend(day_ts)
            stats["active_days"] += 1
            stats["count_distribution"][len(day_ts)] += 1

        current += timedelta(days=1)

    # Record any trailing skip run at the end of the range.
    if consecutive_skips == 1:
        stats["single_skip_runs"] += 1
    elif consecutive_skips == 2:
        stats["double_skip_runs"] += 1

    stats["total_timestamps"] = len(timestamps)
    return timestamps, stats


def format_git_timestamp(ts: datetime) -> str:
    """Format a timezone-aware datetime as 'YYYY-MM-DD HH:MM:SS +HHMM' for git."""
    return ts.strftime("%Y-%m-%d %H:%M:%S %z")


def build_schedule(seed: int | None = None) -> tuple[list[str], dict[str, object]]:
    """Build a chronological git-formatted timestamp schedule from Jan-Oct 2026."""
    timestamps, stats = generate_timestamps(seed=seed)
    schedule = [format_git_timestamp(ts) for ts in timestamps]
    return schedule, stats


def load_state(
    seed: int | None = None,
    persist: bool = False,
) -> tuple[dict[str, object], dict[str, object] | None]:
    """Load commit state from .git/backdate_state.json or generate a new schedule.

    Only persists a newly created state file when persist=True.
    """
    if STATE_FILE.exists():
        with STATE_FILE.open("r", encoding="utf-8") as f:
            return json.load(f), None

    schedule, stats = build_schedule(seed=seed)
    state: dict[str, object] = {
        "schedule": schedule,
        "index": 0,
        "used_messages": [],
    }
    if persist:
        save_state(state)
    return state, stats


def save_state(state: dict[str, object]) -> None:
    with STATE_FILE.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def has_staged_changes() -> bool:
    res = subprocess.run(["git", "diff", "--cached", "--quiet"])
    return res.returncode == 1


def load_messages(path: Path) -> list[str]:
    """Read non-empty stripped commit messages (one per line) from path."""
    if not path.is_file():
        print(f"Error: Messages file not found: {path}", file=sys.stderr)
        sys.exit(1)

    messages = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not messages:
        print(f"Error: Messages file is empty: {path}", file=sys.stderr)
        sys.exit(1)
    return messages


def filter_unused_messages(
    messages: list[str],
    used_messages: list[str],
) -> list[str]:
    """Return unique messages (case-insensitive) not yet present in used_messages."""
    seen = {m.lower() for m in used_messages}
    unused: list[str] = []
    for msg in messages:
        key = msg.lower()
        if key not in seen:
            seen.add(key)
            unused.append(msg)
    return unused


def build_commit_commands(
    msg: str,
    commit_dt: str,
    script_path: str,
    extra_exclude: list[str] | None = None,
) -> list[str]:
    """Build the exact shell commands for one backdated commit."""
    exclude_paths = [script_path] + [
        p for p in (extra_exclude or []) if p != script_path
    ]
    quoted_excludes = " ".join(shlex.quote(p) for p in exclude_paths)
    return [
        "git add .",
        f"git reset -q HEAD -- {quoted_excludes}",
        (
            f"GIT_COMMITTER_DATE={shlex.quote(commit_dt)} "
            f"git commit --no-verify --date={shlex.quote(commit_dt)} "
            f"-m {shlex.quote(msg)}"
        ),
    ]


def write_commands_file(
    output_path: Path,
    entries: list[tuple[int, int, str, str]],
    append: bool = False,
    extra_exclude: list[str] | None = None,
) -> None:
    """Write planned commit command blocks to output_path without running them.

    Each entry is (slot_number_1_based, total_slots, commit_dt, commit_message).
    """
    lines: list[str] = []
    if not append or not output_path.exists():
        lines.extend(
            [
                "#!/usr/bin/env bash",
                "# Planned backdated git commit commands (dry run - NOT executed).",
                f"# Schedule range: {START_DATE.isoformat()}..{END_DATE.isoformat()}",
                f"# Entries written: {len(entries)}",
                "",
            ]
        )
    elif output_path.stat().st_size > 0:
        lines.append("")

    for slot_num, total_slots, commit_dt, msg in entries:
        lines.append(f"# [{slot_num}/{total_slots}] {commit_dt}")
        lines.extend(
            build_commit_commands(msg, commit_dt, SCRIPT_PATH, extra_exclude=extra_exclude)
        )
        lines.append("")

    content = "\n".join(lines)
    if append and output_path.exists():
        with output_path.open("a", encoding="utf-8") as f:
            f.write(content)
    else:
        output_path.write_text(content, encoding="utf-8")


def generate_exact_count_schedule(
    target_count: int,
    seed: int | None = None,
) -> tuple[list[str], dict[str, object]]:
    """Generate exactly target_count chronological git timestamps across START_DATE..END_DATE."""
    rng = random.Random(seed)
    timestamps, stats = generate_timestamps(seed=rng.randint(0, 2**32 - 1))

    if len(timestamps) < target_count:
        best_ts, best_stats = timestamps, stats
        for _ in range(200):
            cand_ts, cand_stats = generate_timestamps(seed=rng.randint(0, 2**32 - 1))
            if len(cand_ts) >= target_count:
                timestamps, stats = cand_ts, cand_stats
                break
            if len(cand_ts) > len(best_ts):
                best_ts, best_stats = cand_ts, cand_stats
        else:
            timestamps, stats = best_ts, best_stats

    if len(timestamps) > target_count:
        timestamps = sorted(rng.sample(timestamps, target_count))
    elif len(timestamps) < target_count:
        existing_set = set(timestamps)
        candidate_days = [
            START_DATE + timedelta(days=offset)
            for offset in range((END_DATE - START_DATE).days + 1)
            if (START_DATE + timedelta(days=offset)) not in PUBLIC_HOLIDAYS
        ]
        if not candidate_days:
            print("Error: No non-holiday days available in date range.", file=sys.stderr)
            sys.exit(1)
        start_sec = START_TIME.hour * 3600 + START_TIME.minute * 60 + START_TIME.second
        end_sec = END_TIME.hour * 3600 + END_TIME.minute * 60 + END_TIME.second
        while len(timestamps) < target_count:
            day = rng.choice(candidate_days)
            sec = rng.randint(start_sec, end_sec)
            ts = datetime.combine(day, time(0, 0, 0), tzinfo=TIMEZONE) + timedelta(seconds=sec)
            if ts not in existing_set:
                existing_set.add(ts)
                timestamps.append(ts)
        timestamps.sort()

    stats["total_timestamps"] = len(timestamps)
    stats["requested_count"] = target_count
    schedule = [format_git_timestamp(ts) for ts in timestamps]
    return schedule, stats


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate random working-day timestamps (Jan-Oct 2026) and plan or "
            "execute backdated git commits using those timestamps."
        )
    )
    parser.add_argument(
        "message",
        nargs="?",
        default=None,
        help="Optional unique commit message. Dry-run writes commands to a file unless --execute is set.",
    )
    parser.add_argument(
        "--messages-file",
        type=Path,
        default=None,
        help=(
            "Optional file containing unique commit messages (one per line). "
            "Uses unused messages automatically in --plan, dry-run, and --execute modes."
        ),
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually run the git commit commands for the next scheduled slot (requires message or --messages-file).",
    )
    parser.add_argument(
        "--plan",
        action="store_true",
        help="Write planned git commands for all generated timestamps to a file without running them.",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=None,
        help="Exact number of commits to write when using --plan.",
    )
    parser.add_argument(
        "--append",
        action="store_true",
        help="Append to the commands output file instead of overwriting it.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional random seed for reproducible output.",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Timestamp output format when neither message nor --plan is given (default: text).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help=(
            f"Output file path (timestamps in generator mode; defaults to "
            f"{DEFAULT_COMMANDS_FILE} in --plan or commit dry-run mode)."
        ),
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print summary statistics to stderr (or stdout when writing to a file).",
    )
    return parser.parse_args()


def print_stats(stats: dict[str, object], to_stdout: bool) -> None:
    stream = sys.stdout if to_stdout else sys.stderr
    print(json.dumps(stats, indent=2), file=stream)


def handle_plan(args: argparse.Namespace) -> None:
    if args.count is not None and not STATE_FILE.exists():
        schedule, stats = generate_exact_count_schedule(args.count, seed=args.seed)
        used_messages: list[str] = []
        start_idx = 0
    else:
        state, stats = load_state(seed=args.seed, persist=False)
        schedule = state["schedule"]  # type: ignore[assignment]
        used_messages = state["used_messages"]  # type: ignore[assignment]
        start_idx = state["index"]  # type: ignore[assignment]

    total = len(schedule)

    if start_idx >= total:
        print(
            f"Error: All {total} scheduled commit slots across "
            f"{START_DATE.isoformat()}..{END_DATE.isoformat()} are exhausted.",
            file=sys.stderr,
        )
        sys.exit(1)

    remaining = total - start_idx
    if args.count is not None and STATE_FILE.exists():
        if args.count > remaining:
            print(
                f"Error: Requested --count {args.count}, but only {remaining} slots "
                f"remain in {STATE_FILE}.",
                file=sys.stderr,
            )
            sys.exit(1)
        planned_count = args.count
    else:
        planned_count = remaining

    extra_exclude: list[str] | None = None
    if args.messages_file is not None:
        unused = filter_unused_messages(load_messages(args.messages_file), used_messages)
        if len(unused) < planned_count:
            print(
                f"Error: Not enough unused unique messages in {args.messages_file}: "
                f"need {planned_count}, found {len(unused)}.",
                file=sys.stderr,
            )
            sys.exit(1)
        messages_for_plan = unused[:planned_count]
        extra_exclude = [os.path.normpath(str(args.messages_file))]
    else:
        messages_for_plan = [
            f"<unique commit message {start_idx + offset + 1}>"
            for offset in range(planned_count)
        ]

    output_path = args.output or DEFAULT_COMMANDS_FILE
    entries = [
        (start_idx + offset + 1, total, schedule[start_idx + offset], msg)
        for offset, msg in enumerate(messages_for_plan)
    ]
    write_commands_file(
        output_path,
        entries,
        append=args.append,
        extra_exclude=extra_exclude,
    )
    print(
        f"Wrote {len(entries)} planned commit command blocks "
        f"(slots {start_idx + 1}..{start_idx + planned_count}) to {output_path}. "
        "No commands were executed."
    )
    if args.stats and stats is not None:
        print_stats(stats, to_stdout=True)


def handle_commit(args: argparse.Namespace) -> None:
    if args.execute and not os.path.isdir(".git"):
        print("Error: Must be run from the repository root.", file=sys.stderr)
        sys.exit(1)

    if args.messages_file is None:
        msg = args.message.strip() if args.message is not None else ""
        if not msg:
            print(
                f'Usage: python3 {SCRIPT_PATH} ("<unique commit message>" | --messages-file FILE) '
                f"[--execute] [--output FILE]",
                file=sys.stderr,
            )
            sys.exit(1)
    else:
        msg = ""

    state, stats = load_state(seed=args.seed, persist=args.execute)
    used_messages: list[str] = state["used_messages"]  # type: ignore[assignment]
    schedule: list[str] = state["schedule"]  # type: ignore[assignment]
    idx: int = state["index"]  # type: ignore[assignment]

    if idx >= len(schedule):
        print(
            f"Error: All {len(schedule)} scheduled commit slots across "
            f"{START_DATE.isoformat()}..{END_DATE.isoformat()} are exhausted.",
            file=sys.stderr,
        )
        sys.exit(1)

    extra_exclude: list[str] | None = None
    if args.messages_file is not None:
        unused = filter_unused_messages(load_messages(args.messages_file), used_messages)
        if not unused:
            print(
                f"Error: No unused unique messages left in {args.messages_file}.",
                file=sys.stderr,
            )
            sys.exit(1)
        msg = unused[0]
        extra_exclude = [os.path.normpath(str(args.messages_file))]
    elif msg.lower() in {m.lower() for m in used_messages}:
        print(f"Error: Duplicate commit message rejected: '{msg}'", file=sys.stderr)
        sys.exit(1)

    commit_dt = schedule[idx]

    if not args.execute:
        output_path = args.output or DEFAULT_COMMANDS_FILE
        write_commands_file(
            output_path,
            [(idx + 1, len(schedule), commit_dt, msg)],
            append=args.append,
            extra_exclude=extra_exclude,
        )
        print(
            f"Dry run: wrote commands for slot [{idx + 1}/{len(schedule)}] at "
            f"{commit_dt} to {output_path} with message: {msg!r}. No commands were executed."
        )
        if args.stats and stats is not None:
            print_stats(stats, to_stdout=True)
        return

    # Stage all working directory changes, excluding this helper script (and messages file).
    exclude_paths = [SCRIPT_PATH] + [
        p for p in (extra_exclude or []) if p != SCRIPT_PATH
    ]
    subprocess.run(["git", "add", "."], check=True)
    subprocess.run(
        ["git", "reset", "-q", "HEAD", "--", *exclude_paths],
        stderr=subprocess.DEVNULL,
    )

    if not has_staged_changes():
        print(
            "Error: No changes detected after `git add .`. Modify code before committing.",
            file=sys.stderr,
        )
        sys.exit(1)

    env = os.environ.copy()
    env["GIT_COMMITTER_DATE"] = commit_dt

    subprocess.run(
        ["git", "commit", "--no-verify", f"--date={commit_dt}", "-m", msg],
        env=env,
        check=True,
    )

    state["index"] = idx + 1
    used_messages.append(msg)
    save_state(state)

    remaining = len(schedule) - (idx + 1)
    print(
        f"Committed [{idx + 1}/{len(schedule)}] at {commit_dt} ({remaining} slots remaining)"
    )


def main() -> None:
    args = parse_args()

    if args.message is not None and args.messages_file is not None:
        print(
            "Error: Pass either a commit message or --messages-file, not both.",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.execute and args.message is None and args.messages_file is None:
        print(
            "Error: --execute requires a commit message or --messages-file.\n"
            f'Usage: python3 {SCRIPT_PATH} ("<unique commit message>" | --messages-file FILE) --execute',
            file=sys.stderr,
        )
        sys.exit(1)

    if args.count is not None:
        if not args.plan:
            print("Error: --count can only be used with --plan.", file=sys.stderr)
            sys.exit(1)
        if args.count <= 0:
            print("Error: --count must be a positive integer.", file=sys.stderr)
            sys.exit(1)

    if args.plan and args.message is not None:
        print(
            "Error: --plan cannot be combined with a commit message.",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.plan:
        handle_plan(args)
        return

    if args.message is not None or args.messages_file is not None:
        handle_commit(args)
        return

    timestamps, stats = generate_timestamps(seed=args.seed)

    iso_values = [ts.isoformat() for ts in timestamps]
    if args.format == "json":
        payload = json.dumps(iso_values, indent=2)
    else:
        payload = "\n".join(iso_values)

    if args.output:
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)

    if args.stats:
        print_stats(stats, to_stdout=bool(args.output))


if __name__ == "__main__":
    main()
