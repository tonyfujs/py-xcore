"""pysdmx artefacts for the write tests, mirroring the bodies proven on QA.

``workflow_codelist`` is the codelist of workflow 4's create
(``docs/api/examples/publish/workflow-codelist-create-sdmx-json-2.0.0.json``);
``workflow_structures`` are the four structures of workflow 5's create
(``workflow-dataset-structures-sdmx-json-2.0.0.json``). Both are built fresh on
every call, so no two tests share one.
"""

from __future__ import annotations

import json
from typing import Any

from pysdmx.model import (
    Code,
    Codelist,
    Component,
    Components,
    Concept,
    ConceptScheme,
    Dataflow,
    DataStructureDefinition,
    DataType,
    ItemReference,
    Role,
)

from tests.fixtures.fxtr_openapi import EXAMPLES_DIR

#: The agency every write test addresses; the only one writes may touch.
SANDBOX: str = "PYXCORE_TEST"

#: The version every write test uses: a draft, so it can be replaced.
DRAFT: str = "1.0.0-draft"

#: The URN of workflow 5's codelist, as a coded dimension must reference it.
AREA_CODELIST_URN: str = (
    f"urn:sdmx:org.sdmx.infomodel.codelist.Codelist={SANDBOX}:CL_WF_AREA({DRAFT})"
)


def workflow_codelist() -> Codelist:
    """Workflow 4's codelist: ``WF_CODELIST`` with codes A and B."""
    return Codelist(
        id="WF_CODELIST",
        agency=SANDBOX,
        version=DRAFT,
        name="py-xcore workflow: the codelist workflow 4 updates",
        items=[Code(id="A", name="Alpha"), Code(id="B", name="Beta")],
    )


def workflow_codelist_replacement() -> Codelist:
    """Workflow 4's replacement: A renamed, B kept, C added."""
    return Codelist(
        id="WF_CODELIST",
        agency=SANDBOX,
        version=DRAFT,
        name="py-xcore workflow: the codelist workflow 4 updates",
        items=[
            Code(id="A", name="Alpha (replaced)"),
            Code(id="B", name="Beta"),
            Code(id="C", name="Gamma"),
        ],
    )


def _concept(item_id: str) -> ItemReference:
    return ItemReference(
        sdmx_type="Concept", agency=SANDBOX, id="CS_WF", version=DRAFT, item_id=item_id
    )


def workflow_data_structure(
    *, local_codes: Codelist | None = None
) -> DataStructureDefinition:
    """Workflow 5's DSD: ``REF_AREA`` coded by ``CL_WF_AREA``, then time and value.

    Args:
        local_codes: Pass the codelist object as well, to build the dimension the
            way pysdmx's writer silently drops (P-17).
    """
    return DataStructureDefinition(
        id="DSD_WF",
        agency=SANDBOX,
        version=DRAFT,
        name="py-xcore workflow: the DSD of the dataset workflow 5 updates",
        components=Components(
            [
                Component(
                    id="REF_AREA",
                    required=True,
                    role=Role.DIMENSION,
                    concept=_concept("REF_AREA"),
                    local_codes=local_codes,
                    local_enum_ref=None if local_codes else AREA_CODELIST_URN,
                ),
                Component(
                    id="TIME_PERIOD",
                    required=True,
                    role=Role.DIMENSION,
                    concept=_concept("TIME_PERIOD"),
                    local_dtype=DataType.PERIOD,
                ),
                Component(
                    id="OBS_VALUE",
                    required=False,
                    role=Role.MEASURE,
                    concept=_concept("OBS_VALUE"),
                    local_dtype=DataType.DECIMAL,
                ),
            ]
        ),
    )


def workflow_area_codelist() -> Codelist:
    """Workflow 5's codelist: ``CL_WF_AREA`` with codes X and Y."""
    return Codelist(
        id="CL_WF_AREA",
        agency=SANDBOX,
        version=DRAFT,
        name="py-xcore workflow: reference areas",
        items=[Code(id="X", name="Area X"), Code(id="Y", name="Area Y")],
    )


def workflow_structures() -> list[Any]:
    """Workflow 5's four structures, in the order of its example body."""
    return [
        workflow_data_structure(),
        Dataflow(
            id="DF_WF",
            agency=SANDBOX,
            version=DRAFT,
            name="py-xcore workflow: the dataset workflow 5 updates",
            structure=(
                "urn:sdmx:org.sdmx.infomodel.datastructure.DataStructure="
                f"{SANDBOX}:DSD_WF({DRAFT})"
            ),
        ),
        workflow_area_codelist(),
        ConceptScheme(
            id="CS_WF",
            agency=SANDBOX,
            version=DRAFT,
            name="py-xcore workflow: concepts",
            items=[
                Concept(id="REF_AREA", name="Reference area"),
                Concept(id="TIME_PERIOD", name="Time period"),
                Concept(id="OBS_VALUE", name="Observation value"),
            ],
        ),
    ]


def publish_example(name: str) -> dict[str, Any]:
    """One body of ``docs/api/examples/publish/``, with the sandbox filled in."""
    text = (EXAMPLES_DIR / "publish" / name).read_text(encoding="utf-8")
    decoded: dict[str, Any] = json.loads(text.replace("{sandbox}", SANDBOX))
    return decoded
