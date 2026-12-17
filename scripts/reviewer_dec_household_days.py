"""Resume the frozen Household benchmark while keeping successive sessions on separate Vietnam dates."""

import argparse
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from reviewer_benchmark import exclusive, read_json
from reviewer_dec_benchmark import load_runs
from reviewer_dec_checkpoint import checkpoint

VIETNAM = timezone(timedelta(hours=7))


def session_progress(out, plan):
    sessions = defaultdict(lambda: {"planned": 0, "done": 0, "dates": set()})
    for block in plan["blocks"]:
        session = sessions[block["session"]]
        session["planned"] += 1
        folder = checkpoint(out, block["key"])
        if folder is None:
            continue
        session["done"] += 1
        for run, _ in load_runs(folder).values():
            for key in ("started_utc", "ended_utc"):
                session["dates"].add(datetime.fromisoformat(run[key]).astimezone(VIETNAM).date())
    return dict(sorted(sessions.items()))


def may_resume(sessions, selected, today):
    if sessions[selected]["done"] == sessions[selected]["planned"]:
        return False
    previous_days = set()
    for number in range(1, selected):
        prior = sessions[number]
        if prior["done"] != prior["planned"]:
            raise ValueError(f"Finish session {number} before starting session {selected}.")
        previous_days.update(prior["dates"])
    if previous_days and today <= max(previous_days):
        raise ValueError(f"Session {selected} requires a Vietnam calendar date after {max(previous_days)}. "
                         "The completed checkpoints are kept.")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", required=True, type=Path)
    parser.add_argument("--session", type=int, choices=(1, 2, 3), help="Omit to inspect the saved run dates")
    args = parser.parse_args()
    out = args.outdir.resolve()
    try:
        protocol = out / "protocol.json"
        if not protocol.is_file():
            raise ValueError("Run reviewer_dec_benchmark.py plan --phase household for this directory first.")
        with exclusive(out):
            plan = read_json(protocol)
            if (plan["identity"]["phase"], plan["identity"]["profile"]) != ("household", "full"):
                raise ValueError("Expected a full Household plan")
            sessions = session_progress(out, plan)
            for number, session in sessions.items():
                dates = ", ".join(str(day) for day in sorted(session["dates"])) or "no completed pair"
                print(f"Session {number}: {session['done']}/{session['planned']} pairs; Vietnam dates: {dates}", flush=True)
            if args.session is None:
                if all(s["done"] == s["planned"] for s in sessions.values()):
                    dates = [s["dates"] for s in sessions.values()]
                    distinct = all(len(ds) == 1 for ds in dates) and len(set.union(*dates)) == len(dates)
                    print("Three distinct single-day sessions." if distinct else
                          "Recorded sessions overlap or span multiple dates; report the actual date coverage.", flush=True)
                return
            if not may_resume(sessions, args.session, datetime.now(VIETNAM).date()):
                print(f"Session {args.session} is complete. No rerun.", flush=True)
                return
        benchmark = Path(__file__).with_name("reviewer_dec_benchmark.py")
        result = subprocess.run([sys.executable, "-X", "utf8", str(benchmark), "resume", "--phase", "household",
                                 "--session", str(args.session), "--outdir", str(out)], check=False)
        raise SystemExit(result.returncode)
    except (OSError, ValueError) as error:
        parser.exit(2, f"ERROR: {error}\n")


if __name__ == "__main__":
    main()
