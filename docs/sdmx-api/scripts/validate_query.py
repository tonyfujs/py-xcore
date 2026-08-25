#!/usr/bin/env python3
"""Lint an SDMX REST **GET URL** against the normative API grammar.

This is an advisory linter, not an oracle. It checks a URL's shape against
``assets/grammar.json``, which is generated from the official OpenAPI definition
of the SDMX REST API. It reports two tiers:

  ERROR -- contradicts the normative grammar (unknown resource, bad vocabulary,
           malformed version, a parameter that belongs to a different resource).
  WARN  -- suspicious but legal. The API is explicitly extensible (see the
           "Extending the SDMX REST API" documentation), so an unrecognised
           query parameter is a hint, never a verdict.

Scope and limits, stated plainly because over-trusting this tool is worse than
not having it:

  * It validates GET URLs only. The OpenAPI definition models GET exclusively;
    the maintenance verbs (POST/PUT/DELETE) and their request bodies are
    specified in prose. Never use this to bless a maintenance request.
  * A clean result means "no known violations", not "this query will succeed".
    It cannot know a service's dataflows, dimension count, or codes, so a
    well-formed key for a non-existent series still lints clean.
  * If it disagrees with a URL that demonstrably works against a real service,
    believe the service and the OpenAPI definition, and report the discrepancy.

Usage:
    python3 validate_query.py URL [URL ...] [--accept MEDIA_TYPE] [--quiet]

Exit status is 1 only when an ERROR was reported.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

GRAMMAR = Path(__file__).resolve().parent.parent / "assets" / "grammar.json"

RESOURCES = ("data", "structure", "schema", "availability", "metadata", "registration")

# Operator vocabulary for the `c` component filter. The OpenAPI schema types `c`
# as a bare object, so the operator list lives in its description prose and in
# the data/availability documentation -- hand-transcribed from there.
C_OPERATORS = ("eq", "ne", "lt", "le", "gt", "ge", "co", "nc", "sw", "ew")

# Minimum number of path segments a resource requires. Trailing segments that
# have a documented default may be omitted ("Default values do not need to be
# supplied if they are the last element in the path"), so most resources accept
# zero. Note this rule comes from the documentation prose, NOT from the OpenAPI
# definition -- unlike the vocabularies and regexes, arity is hand-coded. The
# values below are deliberately permissive: a false ERROR that sends someone to
# "fix" a correct URL costs more than a missed warning.
MIN_SLOTS = {
    "/schema/{context}/{agencyID}/{resourceID}/{version}": 3,   # docs mark these mandatory
    "/registration/id/{registrationID}": 1,                     # the id is the whole query
}


class Report:
    def __init__(self, url: str):
        self.url = url
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    @property
    def ok(self) -> bool:
        return not self.errors


def split_query(query: str) -> list[tuple[str, str]]:
    """Split a query string WITHOUT turning '+' into a space.

    urllib's parse_qs/parse_qsl apply form decoding, where '+' means space. In
    SDMX a literal '+' is meaningful in several places -- it is the AND operator
    in `c[TIME_PERIOD]=ge:2020-01+le:2020-12` and in `sort=CURRENCY+TIME_PERIOD`,
    and it is the latest-stable-version shortcut. Form decoding silently
    destroys all three, so decode with unquote() instead of unquote_plus().
    """
    pairs = []
    if not query:
        return pairs
    for chunk in query.split("&"):
        if not chunk:
            continue
        name, sep, value = chunk.partition("=")
        pairs.append((unquote(name), unquote(value) if sep else ""))
    return pairs


def match_value(value: str, slot: dict) -> str | None:
    """Check one path segment (or query value) against its schema. Returns an error string or None."""
    items = value.split(",") if slot.get("multi") else [value]
    for item in items:
        if item == "":
            continue  # a trailing/empty element is an omitted default
        if "enum" in slot and item not in slot["enum"]:
            allowed = slot["enum"]
            shown = ", ".join(allowed[:8]) + (f", ... ({len(allowed)} total)" if len(allowed) > 8 else "")
            return f"{item!r} is not a valid value; allowed: {shown}"
        pattern = slot.get("pattern")
        # re.fullmatch, never re.match: the singular `version` pattern in the
        # OpenAPI has an unanchored alternation ('^\+|~|(...)$'), so re.match
        # would accept '~garbage' and '+garbage'. fullmatch closes that hole.
        if pattern and not re.fullmatch(pattern, item):
            return f"{item!r} does not match the required syntax for this position"
    return None


def check_c_filter(name: str, value: str, rep: Report) -> None:
    """Validate one c[COMPONENT]=... filter expression."""
    component = name[2:-1] if name.endswith("]") else ""
    if not component:
        rep.error(f"{name!r}: the component filter needs a component id, e.g. c[FREQ]=A")
        return
    # ',' is OR between alternatives; '+' is AND within one alternative.
    for alternative in value.split(","):
        for term in alternative.split("+"):
            if term == "":
                continue
            head, sep, rest = term.partition(":")
            if sep and head not in C_OPERATORS:
                # A bare value may legitimately contain ':' (a timestamp, say), so
                # only complain when the prefix looks like an operator attempt.
                if head.isalpha() and len(head) == 2:
                    rep.error(
                        f"c[{component}]: {head!r} is not a valid operator; "
                        f"expected one of {', '.join(C_OPERATORS)}"
                    )
            if sep and head in C_OPERATORS and rest == "":
                rep.error(f"c[{component}]: operator {head!r} has no value after ':'")


def select_path(segments: list[str], grammar: dict, rep: Report):
    """Pick the path template these segments are addressing."""
    resource = segments[0]
    if resource not in RESOURCES:
        rep.error(
            f"{resource!r} is not an SDMX REST resource. The API defines exactly six: "
            f"{', '.join(RESOURCES)}. There is no dedicated endpoint for listing "
            f"dataflows or codelists -- use /structure/dataflow/*/*/* instead."
        )
        return None, []

    candidates = {t: d for t, d in grammar["paths"].items() if d["resource"] == resource}
    rest = segments[1:]

    # metadata and registration are split into sub-resources by a literal second
    # segment; registration additionally has a context-typed variant.
    literal_subs = {d["literal_prefix"][1]: t for t, d in candidates.items()
                    if len(d["literal_prefix"]) > 1}
    if literal_subs:
        if rest and rest[0] in literal_subs:
            template = literal_subs[rest[0]]
            return template, rest[1:]
        fallback = [t for t, d in candidates.items() if len(d["literal_prefix"]) == 1]
        if fallback:
            return fallback[0], rest
        got = repr(rest[0]) if rest else "nothing"
        rep.error(
            f"/{resource}/ requires one of {', '.join(sorted(literal_subs))} as its next "
            f"segment; got {got}."
            + (" Reference metadata by structure is"
               " /metadata/structure/{structureType}/{agencyID}/{resourceID}/{version} --"
               " the 'structure' segment is required and is easy to drop."
               if resource == "metadata" else "")
        )
        return None, []

    # /structure has two shapes; the item-level one carries a trailing itemID.
    if resource == "structure":
        item_tpl = "/structure/{itemSchemeType}/{agencyID}/{resourceID}/{version}/{itemID}"
        base_tpl = "/structure/{structureType}/{agencyID}/{resourceID}/{version}"
        return (item_tpl if len(rest) > 4 else base_tpl), rest

    return next(iter(candidates)), rest


def validate(url: str, accept: str | None, grammar: dict) -> Report:
    rep = Report(url)
    parts = urlsplit(url)
    raw_path = parts.path if parts.scheme or parts.netloc else (parts.path or url)
    segments = [s for s in raw_path.split("/") if s != ""]

    # Discard any service entry point ahead of the resource keyword
    # (https://host/sdmx/v2/data/... and /data/... must lint identically).
    start = next((i for i, s in enumerate(segments) if s in RESOURCES), None)
    if start is None:
        offender = f"{segments[-1]!r} " if segments else ""
        rep.error(
            f"no SDMX resource in the path: {offender}is not one of the six the API "
            f"defines ({', '.join(RESOURCES)}). Invented endpoints are a common trap -- "
            f"to list dataflows use /structure/dataflow/*/*/*?detail=allstubs, and to list "
            f"codes use /structure/codelist/{{agency}}/{{id}}."
        )
        return rep
    segments = segments[start:]

    template, values = select_path(segments, grammar, rep)
    if template is None:
        return rep

    spec = grammar["paths"][template]
    slots = spec["slots"]

    if len(values) > len(slots):
        rep.error(
            f"too many path segments: {template} accepts at most {len(slots)} "
            f"({', '.join(s['name'] for s in slots)}), got {len(values)}"
        )
        values = values[: len(slots)]

    minimum = MIN_SLOTS.get(template, 0)
    if len(values) < minimum:
        required = ", ".join(s["name"] for s in slots[:minimum])
        rep.error(f"too few path segments: {template} requires at least {required}")

    for slot, value in zip(slots, values):
        problem = match_value(value, slot)
        if problem:
            rep.error(f"path segment {{{slot['name']}}}: {problem}")

    # Which query parameters exist anywhere in the API, and where.
    elsewhere: dict[str, set[str]] = {}
    for tpl, data in grammar["paths"].items():
        for qname in data["query"]:
            elsewhere.setdefault(qname, set()).add(data["resource"])

    seen_components: set[str] = set()
    for name, value in split_query(parts.query):
        base = name.split("[", 1)[0]
        if base == "c":
            if name in seen_components:
                # Documented in the data and availability parameter tables: the
                # filter "may be used multiple times ... but only once per Component".
                rep.error(f"{name} appears more than once; use one filter per component "
                          f"(combine values with ',' for OR and '+' for AND)")
            seen_components.add(name)
            if base not in spec["query"]:
                rep.error(f"{name}: component filters are not available on /{spec['resource']}/")
            else:
                check_c_filter(name, value, rep)
            continue

        if base in spec["query"]:
            problem = match_value(value, spec["query"][base])
            if problem:
                rep.error(f"query parameter {base}: {problem}")
        elif base in elsewhere:
            where = ", ".join(sorted(elsewhere[base]))
            rep.error(
                f"query parameter {base!r} is not available on /{spec['resource']}/ "
                f"(it belongs to: {where})"
            )
        else:
            rep.warn(
                f"query parameter {base!r} is not part of the standard API. That may be "
                f"fine -- services may add their own -- but check the service's own docs."
            )

    if accept:
        catalogue = spec["media_types"]
        for media in [m.strip() for m in accept.split(",") if m.strip()]:
            if media in ("*/*", "application/*"):
                continue
            base, *params = [p.strip() for p in media.split(";")]
            version = next((p.split("=", 1)[1] for p in params if p.startswith("version=")), None)
            # Match on base type plus version only; SDMX-CSV legitimately carries
            # extra parameters (labels, timeFormat, keys) that the catalogue omits.
            hit = any(
                c.split(";")[0] == base
                and (version is None or f"version={version}" in c)
                for c in catalogue
            )
            if not hit:
                rep.warn(
                    f"Accept {media!r} is not in this resource's documented list. "
                    f"Documented: {', '.join(catalogue[:4])}"
                    + (" ..." if len(catalogue) > 4 else "")
                )

    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description="Lint SDMX REST GET URLs against the normative grammar.")
    ap.add_argument("urls", nargs="+", metavar="URL")
    ap.add_argument("--accept", help="Accept header value to check against the resource's media types")
    ap.add_argument("--quiet", action="store_true", help="print only problems")
    args = ap.parse_args()

    grammar = json.loads(GRAMMAR.read_text())
    failed = False
    for url in args.urls:
        rep = validate(url, args.accept, grammar)
        failed |= not rep.ok
        if rep.errors or rep.warnings or not args.quiet:
            print(rep.url)
        for e in rep.errors:
            print(f"  ERROR  {e}")
        for w in rep.warnings:
            print(f"  WARN   {w}")
        if rep.ok and not rep.warnings and not args.quiet:
            print("  no known violations")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
