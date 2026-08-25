#!/usr/bin/env python3
"""Structural / semantic linter for OpenAPI 3.x descriptions.

This is deliberately NOT a conformance validator (use openapi-spec-validator)
and NOT a style linter (use Spectral, Redocly or vacuum). It catches the
semantic problems those tools commonly miss or under-report: dangling
references, unused components, path-template mismatches, version-inappropriate
keywords, undeclared security scopes, and similar.

Reads JSON with no dependencies. YAML needs `pyyaml`.

Usage:
    python oas_lint.py openapi.yaml
    python oas_lint.py openapi.json --format json
    python oas_lint.py openapi.yaml --min-severity error
    python oas_lint.py openapi.yaml --only unused-component,dangling-ref

Exit codes: 0 = nothing at or above --min-severity, 1 = findings, 2 = could
not read or parse the document.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

SEVERITIES = ("info", "warning", "error")

HTTP_METHODS = (
    "get", "put", "post", "delete", "options", "head", "patch", "trace", "query",
)
# Methods that have a dedicated fixed field and so must NOT appear in
# additionalOperations (OAS 3.2).
FIXED_METHOD_NAMES = {m.upper() for m in HTTP_METHODS}

COMPONENT_KINDS = (
    "schemas", "responses", "parameters", "examples", "requestBodies",
    "headers", "securitySchemes", "links", "callbacks", "pathItems", "mediaTypes",
)

# Keywords that only make sense in particular versions.
ONLY_30 = {
    "nullable": "`nullable` does not exist in OAS 3.1+; use `type: [x, \"null\"]`. "
                "It is silently ignored, so the field is no longer nullable.",
}
ONLY_31_PLUS = {
    "webhooks": "`webhooks` was introduced in OAS 3.1.",
    "jsonSchemaDialect": "`jsonSchemaDialect` was introduced in OAS 3.1.",
    "$defs": "`$defs` requires OAS 3.1+ (JSON Schema 2020-12).",
    "const": "`const` requires OAS 3.1+ (JSON Schema 2020-12).",
    "prefixItems": "`prefixItems` requires OAS 3.1+ (JSON Schema 2020-12).",
    "contentMediaType": "`contentMediaType` requires OAS 3.1+.",
    "contentEncoding": "`contentEncoding` requires OAS 3.1+.",
    "unevaluatedProperties": "`unevaluatedProperties` requires OAS 3.1+.",
}
ONLY_32 = {
    "$self": "`$self` was introduced in OAS 3.2.",
    "additionalOperations": "`additionalOperations` was introduced in OAS 3.2.",
    "itemSchema": "`itemSchema` was introduced in OAS 3.2.",
    "prefixEncoding": "`prefixEncoding` was introduced in OAS 3.2.",
    "itemEncoding": "`itemEncoding` was introduced in OAS 3.2.",
    "dataValue": "`dataValue` was introduced in OAS 3.2.",
    "serializedValue": "`serializedValue` was introduced in OAS 3.2.",
    "defaultMapping": "`defaultMapping` was introduced in OAS 3.2.",
    "oauth2MetadataUrl": "`oauth2MetadataUrl` was introduced in OAS 3.2.",
}

OPERATION_ID_RE = re.compile(r"^[a-z][a-zA-Z0-9]*$")
TEMPLATE_RE = re.compile(r"\{([^}/]*)\}")
COMPONENT_KEY_RE = re.compile(r"^[a-zA-Z0-9._-]+$")


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str
    location: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "location": self.location,
            "message": self.message,
        }


@dataclass
class Linter:
    doc: dict[str, Any]
    findings: list[Finding] = field(default_factory=list)

    # --- version helpers -------------------------------------------------

    @property
    def version(self) -> tuple[int, int]:
        raw = str(self.doc.get("openapi", ""))
        parts = raw.split(".")
        try:
            return int(parts[0]), int(parts[1])
        except (IndexError, ValueError):
            return (0, 0)

    def at_least(self, major: int, minor: int) -> bool:
        return self.version >= (major, minor)

    # --- reporting -------------------------------------------------------

    def report(self, rule: str, severity: str, location: str, message: str) -> None:
        self.findings.append(Finding(rule, severity, location, message))

    # --- traversal helpers ----------------------------------------------

    def walk(self, node: Any = None, pointer: str = "") -> Iterator[tuple[str, Any]]:
        """Yield (json_pointer, node) for every dict and list in the document."""
        if node is None:
            node = self.doc
        yield pointer or "/", node
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, (dict, list)):
                    yield from self.walk(value, f"{pointer}/{escape(key)}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                if isinstance(value, (dict, list)):
                    yield from self.walk(value, f"{pointer}/{index}")

    def operations(self) -> Iterator[tuple[str, str, str, dict[str, Any]]]:
        """Yield (path, method, pointer, operation) for every operation."""
        paths = self.doc.get("paths")
        if not isinstance(paths, dict):
            return
        for path, item in paths.items():
            if not isinstance(item, dict):
                continue
            base = f"/paths/{escape(path)}"
            for method in HTTP_METHODS:
                op = item.get(method)
                if isinstance(op, dict):
                    yield path, method, f"{base}/{method}", op
            extra = item.get("additionalOperations")
            if isinstance(extra, dict):
                for method, op in extra.items():
                    if isinstance(op, dict):
                        yield (
                            path,
                            method,
                            f"{base}/additionalOperations/{escape(method)}",
                            op,
                        )

    # --- checks ----------------------------------------------------------

    def run(self) -> list[Finding]:
        self.check_root()
        self.check_component_keys()
        self.check_refs()
        self.check_unused_components()
        self.check_paths_and_parameters()
        self.check_operations()
        self.check_responses()
        self.check_security()
        self.check_tags()
        self.check_servers()
        self.check_version_keywords()
        self.check_schema_pitfalls()
        return self.findings

    # root ----------------------------------------------------------------

    def check_root(self) -> None:
        if "swagger" in self.doc:
            self.report(
                "swagger-2",
                "error",
                "/swagger",
                "This is a Swagger 2.0 document. Convert it to OAS 3.x "
                "(swagger2openapi, redocly) before linting with this script.",
            )
            return
        if "openapi" not in self.doc:
            self.report("missing-openapi", "error", "/", "Missing required `openapi` field.")
        elif self.version == (0, 0):
            self.report(
                "bad-openapi-version",
                "error",
                "/openapi",
                f"`openapi` is not a recognisable version string: {self.doc['openapi']!r}",
            )

        info = self.doc.get("info")
        if not isinstance(info, dict):
            self.report("missing-info", "error", "/", "Missing required `info` object.")
        else:
            for key in ("title", "version"):
                if not info.get(key):
                    self.report(
                        "missing-info-field", "error", f"/info/{key}",
                        f"`info.{key}` is required.",
                    )

        if not any(k in self.doc for k in ("paths", "components", "webhooks")):
            self.report(
                "no-content", "error", "/",
                "At least one of `paths`, `components` or `webhooks` must be present.",
            )

    def check_component_keys(self) -> None:
        components = self.doc.get("components")
        if not isinstance(components, dict):
            return
        for kind in COMPONENT_KINDS:
            group = components.get(kind)
            if not isinstance(group, dict):
                continue
            for name in group:
                if not COMPONENT_KEY_RE.match(str(name)):
                    self.report(
                        "bad-component-key", "error",
                        f"/components/{kind}/{escape(str(name))}",
                        "Component keys must match ^[a-zA-Z0-9._-]+$.",
                    )

    # references ----------------------------------------------------------

    def check_refs(self) -> None:
        for pointer, node in self.walk():
            if not isinstance(node, dict):
                continue
            ref = node.get("$ref")
            if not isinstance(ref, str):
                continue
            if not ref.startswith("#"):
                self.report(
                    "external-ref", "info", join(pointer, "$ref"),
                    f"External reference not checked by this script: {ref}",
                )
                continue
            if resolve_pointer(self.doc, ref[1:]) is _MISSING:
                self.report(
                    "dangling-ref", "error", join(pointer, "$ref"),
                    f"Reference does not resolve within this document: {ref}",
                )
            if self.version < (3, 1):
                siblings = [k for k in node if k != "$ref"]
                if siblings:
                    self.report(
                        "ref-siblings", "warning", pointer,
                        "In OAS 3.0 every key alongside `$ref` is ignored: "
                        + ", ".join(sorted(siblings)),
                    )

    def collect_refs(self) -> set[str]:
        used: set[str] = set()
        for _, node in self.walk():
            if isinstance(node, dict):
                ref = node.get("$ref")
                if isinstance(ref, str) and ref.startswith("#/components/"):
                    used.add(ref)
        # Discriminator mappings reference schemas without using $ref.
        for _, node in self.walk():
            if isinstance(node, dict) and isinstance(node.get("discriminator"), dict):
                disc = node["discriminator"]
                for value in list(disc.get("mapping", {}).values()) + [
                    disc.get("defaultMapping")
                ]:
                    if not isinstance(value, str):
                        continue
                    if value.startswith("#/components/"):
                        used.add(value)
                    elif "/" not in value and "#" not in value:
                        used.add(f"#/components/schemas/{value}")
        return used

    def check_unused_components(self) -> None:
        components = self.doc.get("components")
        if not isinstance(components, dict):
            return
        used = self.collect_refs()
        referenced_schemes = self.security_scheme_names_in_use()
        for kind in COMPONENT_KINDS:
            group = components.get(kind)
            if not isinstance(group, dict):
                continue
            for name in group:
                pointer = f"/components/{kind}/{escape(str(name))}"
                if f"#{pointer}" in used:
                    continue
                # securitySchemes are referenced by name, not by $ref.
                if kind == "securitySchemes" and name in referenced_schemes:
                    continue
                self.report(
                    "unused-component", "warning", pointer,
                    f"`{name}` is defined but never referenced. Unused components "
                    "bloat generated clients and mislead readers.",
                )

    # paths and parameters ------------------------------------------------

    def check_paths_and_parameters(self) -> None:
        paths = self.doc.get("paths")
        if not isinstance(paths, dict):
            return

        normalised: dict[str, list[str]] = {}
        for path in paths:
            key = TEMPLATE_RE.sub("{}", str(path))
            normalised.setdefault(key, []).append(str(path))
        for key, group in normalised.items():
            if len(group) > 1:
                self.report(
                    "identical-paths", "error", "/paths",
                    "These paths differ only in template variable names and are "
                    "therefore identical: " + ", ".join(sorted(group)),
                )

        for path, item in paths.items():
            if not isinstance(item, dict):
                continue
            pointer = f"/paths/{escape(str(path))}"
            if not str(path).startswith("/"):
                self.report(
                    "path-not-absolute", "error", pointer,
                    "Path keys must begin with `/`.",
                )
            template_vars = TEMPLATE_RE.findall(str(path))
            if len(template_vars) != len(set(template_vars)):
                self.report(
                    "duplicate-template-var", "error", pointer,
                    "A template expression appears more than once in this path.",
                )

            item_params = as_list(item.get("parameters"))
            has_ops = any(
                m in item for m in HTTP_METHODS
            ) or isinstance(item.get("additionalOperations"), dict)

            for method, op_pointer, op in self._ops_of(path, item):
                op_params = as_list(op.get("parameters"))
                all_params = item_params + op_params
                declared = self._declared_params(all_params)

                path_param_names = {
                    name for name, loc in declared if loc == "path"
                }
                for var in set(template_vars):
                    if var not in path_param_names:
                        self.report(
                            "missing-path-param", "error", op_pointer,
                            f"Path template `{{{var}}}` has no matching "
                            "`in: path` parameter.",
                        )
                for name in path_param_names:
                    if name not in template_vars:
                        self.report(
                            "orphan-path-param", "error", op_pointer,
                            f"Parameter `{name}` is `in: path` but `{path}` has no "
                            f"`{{{name}}}` template expression.",
                        )

                seen: set[tuple[str, str]] = set()
                for pair in declared:
                    if pair in seen:
                        self.report(
                            "duplicate-parameter", "error", op_pointer,
                            f"Duplicate parameter (name={pair[0]!r}, in={pair[1]!r}). "
                            "Parameters are unique by name + in.",
                        )
                    seen.add(pair)

                locations = {loc for _, loc in declared}
                if "querystring" in locations and "query" in locations:
                    self.report(
                        "query-and-querystring", "error", op_pointer,
                        "`in: querystring` must not coexist with any `in: query` "
                        "parameter in the same operation (OAS 3.2).",
                    )

                for index, param in enumerate(all_params):
                    if not isinstance(param, dict) or "$ref" in param:
                        continue
                    p_ptr = f"{op_pointer}/parameters/{index}"
                    if param.get("in") == "path" and param.get("required") is not True:
                        self.report(
                            "path-param-not-required", "error", p_ptr,
                            f"Path parameter `{param.get('name')}` must set "
                            "`required: true`.",
                        )
                    if ("schema" in param) and ("content" in param):
                        self.report(
                            "param-schema-and-content", "error", p_ptr,
                            "A parameter must have either `schema` or `content`, "
                            "not both.",
                        )
                    if ("schema" not in param) and ("content" not in param):
                        self.report(
                            "param-no-schema-or-content", "warning", p_ptr,
                            "Parameter has neither `schema` nor `content`; its "
                            "type is undefined.",
                        )
                    if (
                        param.get("in") == "header"
                        and str(param.get("name", "")).lower()
                        in {"accept", "content-type", "authorization"}
                    ):
                        self.report(
                            "ignored-header-param", "warning", p_ptr,
                            f"Header parameter `{param.get('name')}` is ignored by "
                            "the specification. Content types come from `content` "
                            "maps and auth from `securitySchemes`.",
                        )

            extra = item.get("additionalOperations")
            if isinstance(extra, dict):
                for method in extra:
                    if str(method).upper() in FIXED_METHOD_NAMES:
                        self.report(
                            "additional-operation-conflict", "error",
                            f"{pointer}/additionalOperations/{escape(str(method))}",
                            f"`{method}` has a dedicated fixed field and must not "
                            "appear in `additionalOperations`.",
                        )

            if not has_ops and not item.get("$ref"):
                self.report(
                    "empty-path-item", "info", pointer,
                    "Path item defines no operations. Legal (e.g. ACL filtering) "
                    "but usually a mistake.",
                )

    def _ops_of(
        self, path: str, item: dict[str, Any]
    ) -> Iterator[tuple[str, str, dict[str, Any]]]:
        base = f"/paths/{escape(str(path))}"
        for method in HTTP_METHODS:
            op = item.get(method)
            if isinstance(op, dict):
                yield method, f"{base}/{method}", op
        extra = item.get("additionalOperations")
        if isinstance(extra, dict):
            for method, op in extra.items():
                if isinstance(op, dict):
                    yield (
                        method,
                        f"{base}/additionalOperations/{escape(str(method))}",
                        op,
                    )

    def _declared_params(self, params: Iterable[Any]) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for param in params:
            if not isinstance(param, dict):
                continue
            if "$ref" in param:
                target = resolve_pointer(self.doc, str(param["$ref"]).lstrip("#"))
                if isinstance(target, dict):
                    param = target
                else:
                    continue
            name, loc = param.get("name"), param.get("in")
            if isinstance(name, str) and isinstance(loc, str):
                out.append((name, loc))
        return out

    # operations ----------------------------------------------------------

    def check_operations(self) -> None:
        seen: dict[str, str] = {}
        for _path, _method, pointer, op in self.operations():
            op_id = op.get("operationId")
            if not op_id:
                self.report(
                    "missing-operation-id", "warning", pointer,
                    "No `operationId`. Generators derive client method names from "
                    "it; without one they invent something unpleasant.",
                )
            else:
                if op_id in seen:
                    self.report(
                        "duplicate-operation-id", "error", pointer,
                        f"`operationId` {op_id!r} is already used at {seen[op_id]}. "
                        "It must be unique across the whole description.",
                    )
                else:
                    seen[op_id] = pointer
                if not OPERATION_ID_RE.match(str(op_id)):
                    self.report(
                        "operation-id-style", "info", f"{pointer}/operationId",
                        f"{op_id!r} is not lowerCamelCase; codegen output will "
                        "reflect this verbatim.",
                    )
            if not op.get("summary"):
                self.report(
                    "missing-summary", "info", pointer,
                    "No `summary`. Documentation renderers use it as the operation "
                    "title and fall back to the raw path without it.",
                )
            if "responses" not in op:
                self.report(
                    "missing-responses", "error", pointer,
                    "Operation has no `responses`.",
                )
            if op.get("requestBody") and _method in ("get", "delete", "head"):
                self.report(
                    "body-on-safe-method", "warning", pointer,
                    f"`requestBody` on {_method.upper()} has undefined semantics "
                    "per RFC 9110. Consider the QUERY method (OAS 3.2).",
                )

    def check_responses(self) -> None:
        for _path, _method, pointer, op in self.operations():
            responses = op.get("responses")
            if not isinstance(responses, dict):
                continue
            codes = [str(c) for c in responses]
            if not any(c.startswith("2") for c in codes):
                self.report(
                    "no-success-response", "warning", f"{pointer}/responses",
                    "No 2xx response documented.",
                )
            has_error = any(
                c.startswith(("4", "5")) or c == "default" for c in codes
            )
            if not has_error:
                self.report(
                    "no-error-response", "warning", f"{pointer}/responses",
                    "No 4xx/5xx or `default` response documented. Consumers cannot "
                    "handle failures they don't know about.",
                )
            for code, response in responses.items():
                r_ptr = f"{pointer}/responses/{escape(str(code))}"
                if not isinstance(code, str):
                    self.report(
                        "unquoted-status-code", "warning", r_ptr,
                        f"Status code {code!r} is not a string. Quote it "
                        f"(`'{code}'`) — unquoted YAML integers break some parsers.",
                    )
                if isinstance(response, dict) and "$ref" not in response:
                    if not response.get("description"):
                        severity = "info" if self.at_least(3, 2) else "error"
                        self.report(
                            "missing-response-description", severity, r_ptr,
                            "Response has no `description`. Required through OAS "
                            "3.1, optional in 3.2 — but most renderers still "
                            "expect it.",
                        )

    # security ------------------------------------------------------------

    def security_requirements(self) -> Iterator[tuple[str, dict[str, Any]]]:
        root = self.doc.get("security")
        if isinstance(root, list):
            for index, requirement in enumerate(root):
                if isinstance(requirement, dict):
                    yield f"/security/{index}", requirement
        for _path, _method, pointer, op in self.operations():
            sec = op.get("security")
            if isinstance(sec, list):
                for index, requirement in enumerate(sec):
                    if isinstance(requirement, dict):
                        yield f"{pointer}/security/{index}", requirement

    def security_scheme_names_in_use(self) -> set[str]:
        return {name for _, req in self.security_requirements() for name in req}

    def check_security(self) -> None:
        components = self.doc.get("components") or {}
        schemes = components.get("securitySchemes")
        schemes = schemes if isinstance(schemes, dict) else {}

        for pointer, requirement in self.security_requirements():
            for name, scopes in requirement.items():
                if name not in schemes:
                    self.report(
                        "undefined-security-scheme", "error", f"{pointer}/{escape(name)}",
                        f"Security requirement names `{name}`, which is not defined "
                        "in components.securitySchemes.",
                    )
                    continue
                scheme = schemes[name]
                if not isinstance(scheme, dict) or "$ref" in scheme:
                    continue
                declared = declared_scopes(scheme)
                stype = scheme.get("type")
                if stype not in ("oauth2", "openIdConnect") and scopes:
                    self.report(
                        "scopes-on-non-oauth", "error", f"{pointer}/{escape(name)}",
                        f"Scopes given for a `{stype}` scheme; only oauth2 and "
                        "openIdConnect take scopes.",
                    )
                if stype == "oauth2" and isinstance(scopes, list):
                    for scope in scopes:
                        if scope not in declared:
                            self.report(
                                "undeclared-scope", "error",
                                f"{pointer}/{escape(name)}",
                                f"Scope {scope!r} is not declared in any flow of "
                                f"`{name}`.",
                            )

        for name, scheme in schemes.items():
            if not isinstance(scheme, dict) or "$ref" in scheme:
                continue
            pointer = f"/components/securitySchemes/{escape(str(name))}"
            stype = scheme.get("type")
            if stype == "oauth2":
                flows = scheme.get("flows")
                if not isinstance(flows, dict) or not flows:
                    self.report(
                        "oauth-no-flows", "error", pointer,
                        "An oauth2 scheme requires a non-empty `flows` object.",
                    )
                else:
                    for flow_name, flow in flows.items():
                        if isinstance(flow, dict) and "scopes" not in flow:
                            self.report(
                                "oauth-flow-no-scopes", "error",
                                f"{pointer}/flows/{escape(str(flow_name))}",
                                "Every OAuth flow requires a `scopes` map, even if "
                                "empty.",
                            )
            elif stype == "apiKey":
                for key in ("name", "in"):
                    if not scheme.get(key):
                        self.report(
                            "apikey-missing-field", "error", f"{pointer}/{key}",
                            f"An apiKey scheme requires `{key}`.",
                        )
            elif stype == "http":
                if not scheme.get("scheme"):
                    self.report(
                        "http-missing-scheme", "error", f"{pointer}/scheme",
                        "An http scheme requires `scheme` (e.g. `bearer`).",
                    )
                if (
                    str(scheme.get("scheme", "")).lower() != scheme.get("scheme")
                ):
                    self.report(
                        "http-scheme-case", "warning", f"{pointer}/scheme",
                        "HTTP auth scheme names are conventionally lowercase.",
                    )
            elif stype == "apiKey" or stype is None:
                pass
            if (
                stype == "apiKey"
                and str(scheme.get("name", "")).lower() == "authorization"
            ):
                self.report(
                    "bearer-as-apikey", "warning", pointer,
                    "An `Authorization` header modelled as apiKey is almost always "
                    "meant to be `type: http, scheme: bearer`, which tooling "
                    "understands.",
                )

        if "security" not in self.doc:
            unsecured = [
                pointer
                for _p, _m, pointer, op in self.operations()
                if "security" not in op
            ]
            if unsecured and schemes:
                self.report(
                    "no-default-security", "warning", "/",
                    f"No root `security` and {len(unsecured)} operation(s) declare "
                    "none either, so they are implicitly public.",
                )

    # tags ----------------------------------------------------------------

    def check_tags(self) -> None:
        declared: dict[str, dict[str, Any]] = {}
        root_tags = self.doc.get("tags")
        if isinstance(root_tags, list):
            for index, tag in enumerate(root_tags):
                if not isinstance(tag, dict):
                    continue
                name = tag.get("name")
                if not name:
                    self.report(
                        "tag-no-name", "error", f"/tags/{index}",
                        "Tag Object requires `name`.",
                    )
                    continue
                if name in declared:
                    self.report(
                        "duplicate-tag", "error", f"/tags/{index}",
                        f"Tag name {name!r} is declared more than once.",
                    )
                declared[name] = tag

        for name, tag in declared.items():
            parent = tag.get("parent")
            if parent is None:
                continue
            if parent not in declared:
                self.report(
                    "tag-parent-undeclared", "error", f"/tags ({name})",
                    f"Tag {name!r} has parent {parent!r}, which is not declared.",
                )
                continue
            seen, cursor = {name}, parent
            while cursor in declared:
                if cursor in seen:
                    self.report(
                        "tag-parent-cycle", "error", f"/tags ({name})",
                        f"Tag hierarchy containing {name!r} contains a cycle.",
                    )
                    break
                seen.add(cursor)
                cursor = declared[cursor].get("parent")
                if cursor is None:
                    break

        for _path, _method, pointer, op in self.operations():
            for tag in as_list(op.get("tags")):
                if isinstance(tag, str) and declared and tag not in declared:
                    self.report(
                        "undeclared-tag", "warning", f"{pointer}/tags",
                        f"Tag {tag!r} is used but not declared at the root, so it "
                        "has no description and renderers order it arbitrarily.",
                    )

    # servers -------------------------------------------------------------

    def check_servers(self) -> None:
        servers = self.doc.get("servers")
        if not servers:
            self.report(
                "no-servers", "warning", "/",
                "No `servers`; consumers will assume a base URL of `/`.",
            )
            return
        if not isinstance(servers, list):
            return
        for index, server in enumerate(servers):
            if not isinstance(server, dict):
                continue
            pointer = f"/servers/{index}"
            url = server.get("url")
            if not url:
                self.report("server-no-url", "error", pointer, "`url` is required.")
                continue
            url = str(url)
            if url.endswith("/") and url != "/":
                self.report(
                    "server-trailing-slash", "warning", f"{pointer}/url",
                    "Trailing slash: server URLs are concatenated with paths, so "
                    "this produces `//path`.",
                )
            if "?" in url or "#" in url:
                self.report(
                    "server-url-query", "error", f"{pointer}/url",
                    "Server URLs must not contain a query or fragment.",
                )
            if "localhost" in url or "127.0.0.1" in url:
                self.report(
                    "server-localhost", "info", f"{pointer}/url",
                    "Points at localhost — fine locally, wrong in a published spec.",
                )
            declared_vars = set(server.get("variables") or {})
            used_vars = set(TEMPLATE_RE.findall(url))
            for name in used_vars - declared_vars:
                self.report(
                    "server-var-undeclared", "error", f"{pointer}/url",
                    f"URL template uses `{{{name}}}` with no matching entry in "
                    "`variables`.",
                )
            for name in declared_vars - used_vars:
                self.report(
                    "server-var-unused", "warning", f"{pointer}/variables/{escape(name)}",
                    f"Variable `{name}` is declared but not used in the URL.",
                )
            for name, variable in (server.get("variables") or {}).items():
                if not isinstance(variable, dict):
                    continue
                v_ptr = f"{pointer}/variables/{escape(str(name))}"
                if "default" not in variable:
                    self.report(
                        "server-var-no-default", "error", v_ptr,
                        "Server variables require `default`.",
                    )
                enum = variable.get("enum")
                if enum is not None:
                    if not enum:
                        self.report(
                            "server-var-empty-enum", "error", v_ptr,
                            "`enum` must not be empty.",
                        )
                    elif variable.get("default") not in enum:
                        self.report(
                            "server-var-default-not-in-enum", "error", v_ptr,
                            "`default` must be one of the `enum` values.",
                        )

    # version-inappropriate keywords --------------------------------------

    def check_version_keywords(self) -> None:
        if self.version == (0, 0):
            return
        for pointer, node in self.walk():
            if not isinstance(node, dict):
                continue
            for key in node:
                if key in ONLY_30 and self.at_least(3, 1):
                    self.report("version-keyword", "error", join(pointer, key), ONLY_30[key])
                elif key in ONLY_31_PLUS and not self.at_least(3, 1):
                    self.report(
                        "version-keyword", "error", join(pointer, key), ONLY_31_PLUS[key]
                    )
                elif key in ONLY_32 and not self.at_least(3, 2):
                    self.report(
                        "version-keyword", "error", join(pointer, key), ONLY_32[key]
                    )
            if not self.at_least(3, 2):
                if node.get("in") == "querystring":
                    self.report(
                        "version-keyword", "error", join(pointer, "in"),
                        "`in: querystring` was introduced in OAS 3.2.",
                    )
                if node.get("style") == "cookie":
                    self.report(
                        "version-keyword", "error", join(pointer, "style"),
                        "`style: cookie` was introduced in OAS 3.2.",
                    )
            for key in ("exclusiveMinimum", "exclusiveMaximum"):
                if isinstance(node.get(key), bool) and self.at_least(3, 1):
                    self.report(
                        "version-keyword", "error", join(pointer, key),
                        f"`{key}` is a number in OAS 3.1+, not a boolean modifier "
                        "on minimum/maximum.",
                    )
            if self.at_least(3, 1) and "format" in node:
                if node.get("format") in ("binary", "byte"):
                    self.report(
                        "legacy-binary-format", "warning", join(pointer, "format"),
                        "OAS 3.1+ uses `contentMediaType` / `contentEncoding` "
                        f"instead of `format: {node['format']}`.",
                    )

    # schema pitfalls -----------------------------------------------------

    def check_schema_pitfalls(self) -> None:
        for pointer, node in self.walk():
            if not isinstance(node, dict):
                continue

            # `required` is legitimately a boolean on Parameter, Header and
            # Request Body Objects; those all carry `in`, `schema` or `content`
            # as a sibling. Inside a Schema Object it is an array and a boolean
            # there is a silent no-op.
            if isinstance(node.get("required"), bool) and not any(
                k in node for k in ("in", "schema", "content")
            ):
                self.report(
                    "required-as-boolean", "error", join(pointer, "required"),
                    "In a Schema Object `required` is an array of property names "
                    "on the parent object, not a boolean on the property. As "
                    "written this enforces nothing.",
                )

            properties = node.get("properties")
            required = node.get("required")
            if isinstance(properties, dict) and isinstance(required, list):
                for name in required:
                    if isinstance(name, str) and name not in properties:
                        # Legitimate when combined with allOf/anyOf/oneOf.
                        if not any(
                            k in node for k in ("allOf", "anyOf", "oneOf", "$ref")
                        ):
                            self.report(
                                "required-unknown-property", "warning",
                                join(pointer, "required"),
                                f"{name!r} is required but not in `properties`.",
                            )

            if "allOf" in node and node.get("additionalProperties") is False:
                self.report(
                    "allof-additional-properties", "warning", pointer,
                    "`additionalProperties: false` alongside `allOf`: subschemas "
                    "are evaluated independently, so properties defined in one "
                    "branch are rejected by the others. Use "
                    "`unevaluatedProperties: false` (OAS 3.1+) instead.",
                )

            disc = node.get("discriminator")
            if isinstance(disc, dict):
                prop = disc.get("propertyName")
                if not prop:
                    self.report(
                        "discriminator-no-property", "error",
                        join(pointer, "discriminator"),
                        "`propertyName` is required.",
                    )
                elif not any(k in node for k in ("oneOf", "anyOf", "allOf")):
                    self.report(
                        "discriminator-without-composition", "warning",
                        join(pointer, "discriminator"),
                        "A discriminator without `oneOf`/`anyOf`/`allOf` has no "
                        "branches to select between.",
                    )
                if (
                    prop
                    and isinstance(node.get("properties"), dict)
                    and prop in node["properties"]
                    and prop not in as_list(node.get("required"))
                    and not self.at_least(3, 2)
                ):
                    self.report(
                        "discriminator-property-optional", "error",
                        join(pointer, "discriminator"),
                        f"Through OAS 3.1 the discriminating property "
                        f"({prop!r}) must be `required`.",
                    )

            if "example" in node and "examples" in node:
                self.report(
                    "example-and-examples", "error", pointer,
                    "`example` and `examples` are mutually exclusive.",
                )

            # Media Type / Parameter Objects take a MAP of Example Objects;
            # Schema Objects take an ARRAY of raw values.
            examples = node.get("examples")
            looks_like_schema = any(
                k in node
                for k in ("type", "properties", "items", "allOf", "oneOf", "anyOf")
            )
            if isinstance(examples, list) and not looks_like_schema:
                self.report(
                    "examples-wrong-shape", "warning", join(pointer, "examples"),
                    "An array `examples` is the JSON Schema keyword. Media Type, "
                    "Parameter and Header Objects take a map of named Example "
                    "Objects instead.",
                )
            if isinstance(examples, dict) and looks_like_schema and self.at_least(3, 1):
                self.report(
                    "examples-wrong-shape", "warning", join(pointer, "examples"),
                    "Inside a Schema Object, `examples` is a JSON Schema keyword "
                    "and must be an array of values, not a map.",
                )


_MISSING = object()


def escape(token: str) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def join(pointer: str, token: str) -> str:
    """Append a token to a JSON Pointer without producing a doubled slash."""
    base = "" if pointer in ("", "/") else pointer
    return f"{base}/{escape(token)}"


def unescape(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def resolve_pointer(doc: Any, pointer: str) -> Any:
    """Resolve an RFC 6901 JSON Pointer, returning _MISSING if it dangles."""
    if pointer in ("", "/"):
        return doc
    node = doc
    for token in pointer.lstrip("/").split("/"):
        token = unescape(token)
        if isinstance(node, dict):
            if token not in node:
                return _MISSING
            node = node[token]
        elif isinstance(node, list):
            try:
                node = node[int(token)]
            except (ValueError, IndexError):
                return _MISSING
        else:
            return _MISSING
    return node


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def declared_scopes(scheme: dict[str, Any]) -> set[str]:
    scopes: set[str] = set()
    flows = scheme.get("flows")
    if isinstance(flows, dict):
        for flow in flows.values():
            if isinstance(flow, dict) and isinstance(flow.get("scopes"), dict):
                scopes.update(flow["scopes"])
    return scopes


def load(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError:
            raise SystemExit(
                "Reading YAML needs pyyaml: pip install pyyaml "
                "(JSON documents work with no dependencies)."
            )
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: top level is not a mapping.")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Structural linter for OpenAPI 3.x descriptions."
    )
    parser.add_argument("path", type=Path, help="openapi.yaml / openapi.json")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument(
        "--min-severity",
        choices=SEVERITIES,
        default="info",
        help="Only report findings at or above this level (default: info).",
    )
    parser.add_argument(
        "--only",
        default="",
        help="Comma-separated rule names to restrict output to.",
    )
    args = parser.parse_args(argv)

    if not args.path.exists():
        print(f"No such file: {args.path}", file=sys.stderr)
        return 2
    try:
        doc = load(args.path)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - surface any parse failure plainly
        print(f"{args.path}: could not parse: {exc}", file=sys.stderr)
        return 2

    findings = Linter(doc).run()

    floor = SEVERITIES.index(args.min_severity)
    findings = [f for f in findings if SEVERITIES.index(f.severity) >= floor]
    if args.only:
        wanted = {r.strip() for r in args.only.split(",") if r.strip()}
        findings = [f for f in findings if f.rule in wanted]

    findings.sort(key=lambda f: (-SEVERITIES.index(f.severity), f.location, f.rule))

    if args.format == "json":
        print(json.dumps([f.as_dict() for f in findings], indent=2))
    else:
        if not findings:
            print(f"{args.path}: no findings at or above '{args.min_severity}'.")
        else:
            width = max(len(f.severity) for f in findings)
            for f in findings:
                print(f"{f.severity.upper():<{width + 1}} {f.location}")
                print(f"{'':<{width + 1}} [{f.rule}] {f.message}")
            counts = {s: sum(1 for f in findings if f.severity == s) for s in SEVERITIES}
            print(
                f"\n{len(findings)} finding(s): "
                f"{counts['error']} error, {counts['warning']} warning, "
                f"{counts['info']} info"
            )

    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
