"""Canned responses for the client tests, built from the captured payloads.

Everything here derives from ``docs/api/examples/`` so the offline suite
exercises exactly the bytes the QA service emitted.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from tests.fixtures.fxtr_openapi import EXAMPLES_DIR

#: Base URL used by the fake service; nothing is ever sent to it.
BASE_URL: str = "https://xcore.test/sdmx"

#: A made-up API key; it only ever reaches the fake service.
FAKE_API_KEY: str = "pyxcore-unit-test-key-0123456789"

#: The arrays a conforming service returns for ``references=descendants``.
DESCENDANT_ARRAYS: frozenset[str] = frozenset(
    {"dataflows", "dataStructures", "codelists", "conceptSchemes", "agencySchemes"}
)


def example_bytes(name: str) -> bytes:
    """The raw bytes of one captured payload."""
    return (EXAMPLES_DIR / name).read_bytes()


def _example_json(name: str) -> dict[str, Any]:
    decoded: dict[str, Any] = json.loads(example_bytes(name))
    return decoded


def descendants_message() -> bytes:
    """``structure-references-all.json`` trimmed to what ``descendants`` returns.

    The capture was taken with ``references=all`` and also carries
    ``categorySchemes``, ``categorisations``, ``contentConstraints`` and a
    ``metadataStructures`` entry that pysdmx cannot decode (P-04). Trimming it
    gives the generic client a payload a conforming service would send.
    """
    doc = _example_json("structure-references-all.json")
    doc["data"] = {k: v for k, v in doc["data"].items() if k in DESCENDANT_ARRAYS}
    return json.dumps(doc).encode("utf-8")


def codelist_message() -> bytes:
    """A structure message holding only the ``CL_PROVINCES`` codelist."""
    doc = _example_json("structure-references-all.json")
    codelists = [c for c in doc["data"]["codelists"] if c["id"] == "CL_PROVINCES"]
    doc["data"] = {"codelists": codelists}
    return json.dumps(doc).encode("utf-8")


def availability_message(*constraints: dict[str, Any]) -> bytes:
    """An availability message holding ``constraints``.

    With no argument it holds one :func:`availability_constraint`.
    """
    doc = {
        "meta": {
            "id": "IREF000001",
            "prepared": "2026-01-01T00:00:00Z",
            "sender": {"id": "TEST"},
        },
        "data": {"dataConstraints": list(constraints or [availability_constraint()])},
    }
    return json.dumps(doc).encode("utf-8")


def availability_constraint(**overrides: Any) -> dict[str, Any]:
    """A minimal constraint with role ``Actual``; ``overrides`` replace its keys.

    Passing ``None`` for a key removes it.
    """
    constraint: dict[str, Any] = {
        "role": "Actual",
        "id": "C",
        "agencyID": "SDMX",
        "version": "1.0",
        "name": "Availability",
        "annotations": [{"id": "obs_count", "title": "3", "type": "sdmx_metrics"}],
        "constraintAttachment": {
            "dataflows": [
                "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=TN1:F(1.0)"
            ]
        },
        "cubeRegions": [
            {
                "include": True,
                "keyValues": [
                    {"id": "REF_AREA", "values": ["A", "B"]},
                    {
                        "id": "TIME_PERIOD",
                        "timeRange": {
                            "startPeriod": {"period": "2014", "isInclusive": True},
                            "endPeriod": {"period": "2017", "isInclusive": True},
                        },
                    },
                ],
            }
        ],
    }
    constraint.update(overrides)
    return {key: value for key, value in constraint.items() if value is not None}


def header_only_csv() -> bytes:
    """The SDMX-CSV header of ``data.csv`` alone: what an empty result looks like."""
    return example_bytes("data.csv").split(b"\n", 1)[0] + b"\n"


class FakeService:
    """An ``httpx.MockTransport`` handler serving captured payloads.

    A read routes on the request path: ``/structure/codelist/`` gets the
    codelist message, ``/structure/datastructure/`` the DSD capture, any other
    ``/structure/`` path ``structure_body``; ``/availability/`` gets
    ``availability_body``; ``/data/`` gets ``data_body``. A path containing
    ``/NOPE/`` answers ``404`` with the captured body.

    Any other method is a write, answered with ``write_status`` and
    ``write_body``. When ``required_key`` is set, a write that does not carry
    it in ``x-api-key`` gets xcore's ``401`` instead. Every request is recorded.
    """

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.structure_body: bytes = descendants_message()
        self.data_body: bytes = example_bytes("data.csv")
        self.availability_body: bytes = example_bytes("availability-exact.json")
        self.write_status: int = 201
        self.write_body: bytes = b""
        self.write_content_type: str = "application/json"
        self.required_key: str | None = None

    @property
    def urls(self) -> list[str]:
        """Every URL requested so far, in order."""
        return [str(request.url) for request in self.requests]

    @property
    def writes(self) -> list[httpx.Request]:
        """Every request that was not a ``GET``, in order."""
        return [request for request in self.requests if request.method != "GET"]

    def _answer_write(self, request: httpx.Request) -> httpx.Response:
        if (
            self.required_key is not None
            and request.headers.get("x-api-key") != self.required_key
        ):
            return _json_response(
                401, example_bytes("publish/write-unauthorized-response.json")
            )
        return httpx.Response(
            self.write_status,
            content=self.write_body,
            headers={"content-type": self.write_content_type},
        )

    def client(self) -> httpx.Client:
        """A client whose transport is this fake; the caller closes it."""
        return httpx.Client(transport=httpx.MockTransport(self))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method != "GET":
            return self._answer_write(request)
        path = request.url.path
        if "/NOPE/" in path:
            return _json_response(404, example_bytes("error-notfound.json"))
        if "/structure/codelist/" in path:
            return _structure_response(codelist_message())
        if "/structure/datastructure/" in path:
            return _structure_response(example_bytes("structure-datastructure.json"))
        if "/structure" in path:
            return _structure_response(self.structure_body)
        if "/availability/" in path:
            return _json_response(200, self.availability_body)
        if "/data/" in path:
            return httpx.Response(
                200,
                content=self.data_body,
                headers={"content-type": "application/vnd.sdmx.data+csv"},
            )
        return _json_response(400, b'{"message":"resource is not an artefact name"}')


def _structure_response(body: bytes) -> httpx.Response:
    return httpx.Response(
        200,
        content=body,
        headers={"content-type": "application/vnd.sdmx.structure+json;version=2.0.0"},
    )


def _json_response(status: int, body: bytes) -> httpx.Response:
    return httpx.Response(
        status, content=body, headers={"content-type": "application/json"}
    )
