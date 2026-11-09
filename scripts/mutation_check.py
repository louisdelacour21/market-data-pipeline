"""Threshold mutation test: does the test suite notice when a check's threshold is wrong?

Each numeric entry of qc.PARAMS is multiplied by 0.25 and by 4 in turn (a mutant) and the fast tests are run (property tests excluded). A mutant is
killed when at least one test fails. A survivor is a threshold that no test pins: the suite would not notice it drifting. Writes docs/MUTATION.md.

    python scripts/mutation_check.py
"""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, "src")
from mdq import qc

FACTORS = (0.25, 4.0)
BASE = copy.deepcopy(qc.PARAMS)


def leaves(d, path=()):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from leaves(v, (*path, k))
        else:
            yield (*path, k), v


def mutate(path, value):
    d = qc.PARAMS
    for k in path[:-1]:
        d = d[k]
    d[path[-1]] = value


def suite_passes():
    return pytest.main(["-q", "-x", "-p", "no:cacheprovider", "-k", "not property", "tests/test_mdq.py", "tests/test_more.py", "tests/test_thresholds.py"]) == 0


def main():
    assert suite_passes(), "the suite must pass on the unmutated code"
    rows, killed, total = [], 0, 0
    for path, v in leaves(BASE):
        res = []
        for f in FACTORS:
            mutate(path, v * f)
            ok = suite_passes()
            mutate(path, v)
            res.append("survived" if ok else "killed")
            total += 1
            killed += not ok
        rows.append(f"| `{'.'.join(path)}` | {v} | {res[0]} | {res[1]} |")
    survivors = [r.split("|")[1].strip() for r in rows if "survived" in r]
    md = ["# Threshold mutation test", "",
          f"Each numeric threshold of `qc.PARAMS` is multiplied by {FACTORS[0]} and by {FACTORS[1]} and the fast test suite is run (`scripts/mutation_check.py`). "
          "A mutant is killed when a test fails.", "", f"**{killed} of {total} mutants killed.**", "",
          "| Parameter | Value | x0.25 | x4 |", "|---|---|---|---|"] + rows
    md += ["", f"Survivors, thresholds that no test pins: {', '.join(survivors) or 'none'}.", "",
           "Limits: only threshold mutants, not mutants of the code (a flipped comparison or a dropped line); a surviving mutant may still be exercised by the bench and the labelled sample, "
           "which are not unit tests; killing a mutant says a test notices the change, not that the test's expectation is right."]
    Path("docs/MUTATION.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
