"""Run the desktop test suite (`tests/`) on the stand-in toolkit and report what fails.

    python web/tools/desktop_suite.py --out DIR [--jobs 6] [--timeout 900] [name ...]

Each test file runs in its own process with `standin_plugin`. DIR gets one log per file and `summary.json`.
The names pick test files (`test_sheet`), all files when none is given. The report lists the counts per file and
the most frequent failure reasons over all of them.

A test that reads pixels cannot pass: the stand-in keeps no pixels, the page draws them. Those are counted apart.
"""

import argparse
import collections
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PIXELS = "is not available in the browser build"
COUNT = re.compile(r"(\d+) (passed|failed|error|errors|skipped|xfailed|xpassed)")


def run_file(test, out, timeout):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "web" / "tools"), PYTHONUTF8="1")
    start = time.time()
    command = [sys.executable, "-m", "pytest", str(test), "-p", "standin_plugin", "-p", "no:cacheprovider", "-q",
               "--tb=short"]
    try:
        run = subprocess.run(command, cwd=str(ROOT), env=env, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=timeout)
        text, ended = run.stdout + "\n" + run.stderr, "done"
    except subprocess.TimeoutExpired as error:
        raw = error.stdout or b""
        text, ended = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw, "timeout"
    (out / (test.stem + ".txt")).write_text(text, encoding="utf-8")
    counts = {}
    lines = [line for line in text.splitlines() if line.strip()]
    for line in reversed(lines[-12:]):
        found = COUNT.findall(line)
        if found and " in " in line:
            counts = {name.rstrip("s") if name.startswith("error") else name: int(number) for number, name in found}
            break
    reasons = []
    name = ""
    for line in text.splitlines():
        head = re.match(r"_{3,} (.+?) _{3,}$", line)
        if head:
            name = head.group(1)
        elif line.startswith("E  ") and name:
            reasons.append((name, line[1:].strip()))
            name = ""
    return {"file": test.stem, "ended": ended, "seconds": round(time.time() - start, 1), "counts": counts,
            "reasons": reasons}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*")
    parser.add_argument("--out", required=True)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tests = [t for t in sorted((ROOT / "tests").glob("test_*.py")) if not args.names or t.stem in args.names]
    rows = []
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for row in pool.map(lambda t: run_file(t, out, args.timeout), tests):
            rows.append(row)
            counts = row["counts"]
            print(f"{row['file']:34s} {row['seconds']:7.1f}s  {row['ended']:7s} "
                  f"passed {counts.get('passed', 0):4d}  failed {counts.get('failed', 0):4d}  "
                  f"error {counts.get('error', 0):3d}", flush=True)
    (out / "summary.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    total = collections.Counter()
    for row in rows:
        total.update(row["counts"])
    pixels = sum(1 for row in rows for _, reason in row["reasons"] if PIXELS in reason)
    print(f"\ntotal: {dict(total)}; {pixels} of the failures read pixels")
    grouped = collections.Counter(re.sub(r"0x[0-9A-Fa-f]+|'[^']{0,60}'|\d+", "#", reason)[:150]
                                  for row in rows for _, reason in row["reasons"] if PIXELS not in reason)
    print("\nmost frequent reasons:")
    for reason, count in grouped.most_common(40):
        print(f"{count:5d}  {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
