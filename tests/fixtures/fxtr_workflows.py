"""A minimal workflow manifest for the workflow builder's offline tests.

One read workflow and one write workflow, shaped like ``docs/api/workflows.yaml``.
The write sends the codelist body the ``publish_dir`` fixture provides.
"""

from __future__ import annotations

from typing import Any

from tests.fixtures.fxtr_probes import CODELIST_FILE, ENVIRONMENT

#: The workflow environment: the probe environment plus the chosen dataflow.
WORKFLOW_ENVIRONMENT: dict[str, str] = {
    **ENVIRONMENT,
    "flow_agency": "TN1",
    "flow_id": "MILLED_RICE",
    "flow_version": "1.0",
}

#: The ``Content-Type`` of the fixture codelist body.
STRUCTURE_XML: str = "application/vnd.sdmx.structure+xml;version=3.0.0"

#: The ``Content-Type`` the service labels SDMX-JSON structure messages with.
STRUCTURE_JSON: str = "application/vnd.sdmx.structure+json; version=2.0.0"

READ_WHERE: str = "WF-1 / list"
WRITE_WHERE: str = "WF-2 / create"


def workflow_manifest() -> dict[str, Any]:
    """A sound workflow manifest: one read step, one sandbox write step.

    Returns:
        A fresh manifest; callers may mutate it.
    """
    return {
        "title": "test workflows",
        "description": "Workflows for the tests.\n",
        "environment": dict(WORKFLOW_ENVIRONMENT),
        "workflows": [
            {
                "id": "WF-1",
                "title": "read",
                "summary": "A read.",
                "steps": [
                    {
                        "name": "list",
                        "path": "/structure/dataflow",
                        "query": {"detail": "allstubs"},
                        "expect": "200",
                        "checks": [
                            {"basis": "normative", "rule": "200", "status": 200},
                            {
                                "basis": "none",
                                "rule": "the chosen dataflow is listed",
                                "json_some": [
                                    {
                                        "path": "data.dataflows",
                                        "match": {"id": "{flow_id}"},
                                    }
                                ],
                            },
                        ],
                    }
                ],
            },
            {
                "id": "WF-2",
                "title": "write",
                "summary": "A write.",
                "steps": [
                    {
                        "name": "create",
                        "path": "/structure",
                        "method": "POST",
                        "auth": "bearer",
                        "body": CODELIST_FILE,
                        "headers": {"Content-Type": STRUCTURE_XML},
                        "expect": "201",
                        "checks": [
                            {"basis": "normative", "rule": "201", "status": 201}
                        ],
                    }
                ],
            },
        ],
    }


def read_step(manifest: dict[str, Any]) -> dict[str, Any]:
    """The fixture's read step, for tests that mutate it."""
    step: dict[str, Any] = manifest["workflows"][0]["steps"][0]
    return step


def write_step(manifest: dict[str, Any]) -> dict[str, Any]:
    """The fixture's write step, for tests that mutate it."""
    step: dict[str, Any] = manifest["workflows"][1]["steps"][0]
    return step
