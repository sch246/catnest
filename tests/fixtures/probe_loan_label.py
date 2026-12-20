#!/usr/bin/env python3
# blind: LABEL
# atoms: LABEL
# candidate: artifacts/answer.py
# kind: ANCHORED
# summary: 独立行为裁判：动态执行交卷并核对借期计算结果
# watches: artifacts/answer.py, probes/probe_label.py

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path

EXPECTED_DAYS = {
    "general": 7,
    "reserved": 7,
    "reference": 3,
}


def load_candidate(path: Path):
    spec = importlib.util.spec_from_file_location("catnest_candidate_answer", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load candidate module: {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--repo", default=".")
    args = ap.parse_args()

    candidate = Path(args.root) / "artifacts" / "answer.py"
    if not candidate.is_file():
        print(f"missing candidate: {candidate}")
        return 1

    try:
        mod = load_candidate(candidate)
    except Exception as exc:
        print(f"candidate execution failed: {exc}")
        return 1

    fn = getattr(mod, "loan_days", None)
    if not callable(fn):
        print("candidate must define callable loan_days(category)")
        return 1

    for category, expected in EXPECTED_DAYS.items():
        actual = fn(category)
        if actual != expected:
            print(f"loan_days({category!r})={actual!r}, expected {expected!r}")
            return 1

    print("behavior checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
