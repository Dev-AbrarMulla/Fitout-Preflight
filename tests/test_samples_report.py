"""Report: the ACTIVE checks (placeholder, or Person 2's checks/ once added) against every pack's expected_issues.

This only reports; the real rules belong to Person 2. Run with -s to see it:  pytest -s tests/test_samples_report.py
"""
import json

from api import integrations
from api.config import settings


def test_report_active_checks_against_ground_truth():
    lines, caught, expected_total, false_flags = [], 0, 0, 0
    for pack_dir in sorted(p for p in (settings.samples_dir / "packs").iterdir() if p.is_dir()):
        pack = json.loads((settings.data_dir / "extracted" / f"{pack_dir.name}.json").read_text(encoding="utf-8"))
        expected = {(i["type"], i["field"], tuple(sorted(i["documents"])))
                    for i in json.loads((pack_dir / "ground_truth.json").read_text(encoding="utf-8"))["expected_issues"]}
        found = {(f["type"], f["field"], tuple(sorted(f["documents"]))) for f in integrations.run_checks(pack)}
        caught += len(expected & found)
        expected_total += len(expected)
        false_flags += len(found - expected)
        lines.append(f"{pack_dir.name:38} caught {len(expected & found)}/{len(expected)}"
                     f"  missed {sorted(expected - found) or '-'}  extra {sorted(found - expected) or '-'}")
    print(f"\nChecks implementation: {integrations.CHECKS_IMPL}")
    print("\n".join(lines))
    print(f"Issue recall: {caught}/{expected_total}   False flags: {false_flags}")
    assert expected_total > 0
