#!/usr/bin/env python3
"""Mirror the upstream SDMX REST documentation into this skill's references/.

The reference files are a 1:1 mirror of ``doc/*.md`` -- same base names, same
content -- so that when the SDMX Technical Working Group revises the
documentation, resyncing is a diff rather than a rewrite. Cross-links between
documents keep working precisely because the names match.

Where an upstream example contradicts the normative OpenAPI definition, the
correction is applied here as versioned data rather than as a manual edit, and a
visible note is inserted so readers can see what was changed and why. Silently
shipping a broken example would defeat the point of the skill; silently
"fixing" one without saying so would make the mirror untrustworthy.

Usage:
    python3 scripts/sync_references.py            # regenerate references/
    python3 scripts/sync_references.py --check    # fail if references/ is stale
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
REPO = SKILL.parent.parent
DOCS = REPO / "doc"
REFS = SKILL / "references"

# index.md is deliberately not mirrored: SKILL.md is this skill's index, and two
# competing tables of contents would be worse than one.
SKIP = {"index.md"}

# (file, exact original text, replacement, explanation shown to the reader).
# Every entry must be justified by the normative OpenAPI definition, not by taste.
CORRECTIONS = [
    (
        "metadata.md",
        "- To retrieve metadatasets against version 1.0.0 of the DSD with id ECB_EXR1 maintained by the ECB, as well as the code lists and the concepts used in the DSD:\n\n"
        "        https://ws-entry-point/metadata/datastructure/ECB/ECB_EXR1/1.0.0?references=children&detail=referencepartial\n",
        "- To retrieve metadatasets reported against version 1.0.0 of the DSD with id ECB_EXR1 maintained by the ECB:\n\n"
        "        https://ws-entry-point/metadata/structure/datastructure/ECB/ECB_EXR1/1.0.0\n",
        "upstream (doc/metadata.md) omits the required `structure` path segment and uses "
        "`references`/`detail=referencepartial`, which belong to `/structure/` queries and are "
        "not defined for `/metadata/` -- see the parameter table above and the syntax block",
    ),
    (
        "metadata.md",
        "        https://ws-entry-point/metadata/datastructure/ECB/ECB_EXR1\n",
        "        https://ws-entry-point/metadata/structure/datastructure/ECB/ECB_EXR1\n",
        "upstream omits the required `structure` path segment",
    ),
    (
        "metadata.md",
        "- To retrieve metadatasets  against any DSD maintained by the ECB (latest version), as well as the dataflows using these DSDs:\n\n"
        "        https://ws-entry-point/metadata/datastructure/ECB?references=dataflow\n",
        "- To retrieve metadatasets against any DSD maintained by the ECB (latest version):\n\n"
        "        https://ws-entry-point/metadata/structure/datastructure/ECB\n",
        "upstream omits the required `structure` path segment and uses `references`, which is "
        "not defined for `/metadata/` queries",
    ),
    (
        "metadata.md",
        "        https://ws-entry-point/metadata/dataflow/?detail=allStubs\n",
        "        https://ws-entry-point/metadata/structure/dataflow/?detail=allstubs\n",
        "upstream omits the required `structure` path segment and capitalises the detail value; "
        "the enumerated value is `allstubs`",
    ),
    (
        "structures.md",
        "        https://ws-entry-point/structure/all/ECB?detail=allstubs\n",
        "        https://ws-entry-point/structure/*/ECB?detail=allstubs\n",
        "upstream uses `all` as the artefact-type wildcard, which is the SDMX 2.1 idiom. "
        "SDMX 3.x spells it `*`, and `all` is absent from the structureType enumeration",
    ),
]


def commit() -> str:
    """Last commit that touched doc/ -- not HEAD, so the recorded provenance
    means "the documentation state this mirrors" and stops churning on
    unrelated commits."""
    try:
        return subprocess.check_output(
            ["git", "-C", str(REPO), "log", "-1", "--format=%h", "--", "doc"],
            stderr=subprocess.DEVNULL, text=True).strip() or "unknown"
    except Exception:
        return "unknown"


def render(name: str, sha: str) -> tuple[str, int]:
    text = (DOCS / name).read_text()
    notes = []
    for fname, old, new, why in CORRECTIONS:
        if fname != name:
            continue
        if old in text:
            text = text.replace(old, new, 1)
            notes.append(why)
        elif new in text:
            # Upstream has adopted this correction. Nothing to do, and no note to
            # print -- the mirror and the source now agree. The entry can be
            # dropped from CORRECTIONS at the next tidy-up.
            continue
        else:
            raise SystemExit(
                f"sync_references: correction for {name} matches neither the original\n"
                f"  upstream text nor the corrected form. Upstream has changed in some\n"
                f"  other way; re-check whether this correction is still needed:\n"
                f"    {why}"
            )

    header = [
        f"<!-- Mirrored from doc/{name} in sdmx-twg/sdmx-rest at {sha}."
        f" Regenerate with scripts/sync_references.py -->",
        "",
        f"> **Source:** `doc/{name}` of the normative SDMX REST API repository"
        f" (OpenAPI 2.2.2, SDMX 3.1), mirrored at commit `{sha}`.",
    ]
    if notes:
        header.append(">")
        header.append("> **Corrections applied to upstream examples in this copy:**")
        for why in notes:
            header.append(f"> - {why}.")
        header.append(">")
        header.append("> The corrected forms are what the normative OpenAPI definition accepts;"
                      " they are verified by `evals/run_selftest.py`.")
    header.append("")
    return "\n".join(header) + "\n" + text, len(notes)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    sha = commit()

    names = sorted(p.name for p in DOCS.glob("*.md") if p.name not in SKIP)
    REFS.mkdir(parents=True, exist_ok=True)
    stale = []
    applied = 0
    for name in names:
        want, n = render(name, sha)
        applied += n
        dest = REFS / name
        if args.check:
            # Compare bodies only; the header carries a commit hash that moves on
            # every commit and would otherwise report spurious staleness.
            if not dest.exists():
                stale.append(f"missing: references/{name}")
            elif dest.read_text().split("\n", 1)[-1].split(">\n", 1)[-1] != want.split("\n", 1)[-1].split(">\n", 1)[-1]:
                stale.append(f"stale: references/{name}")
        else:
            dest.write_text(want)

    extra = [p.name for p in REFS.glob("*.md") if p.name not in names]
    if extra:
        stale.extend(f"unexpected: references/{n}" for n in extra)

    if args.check:
        if stale:
            print("references/ is out of sync with doc/:", file=sys.stderr)
            for s in stale:
                print(f"  {s}", file=sys.stderr)
            print("  Regenerate: python3 scripts/sync_references.py", file=sys.stderr)
            return 1
        print(f"references/ is in sync with doc/ ({len(names)} files)")
        return 0

    if applied:
        print(f"Synced {len(names)} reference files from doc/ at {sha} "
              f"({applied} of {len(CORRECTIONS)} corrections applied)")
    else:
        print(f"Synced {len(names)} reference files from doc/ at {sha}; upstream already "
              f"matches all {len(CORRECTIONS)} recorded corrections -- they can be retired")
    return 0


if __name__ == "__main__":
    sys.exit(main())
