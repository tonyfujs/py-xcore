"""Turn response bytes into pysdmx objects."""

from __future__ import annotations

import json
import logging
from io import BytesIO

import pandas as pd
from pysdmx.errors import Invalid
from pysdmx.io import read_sdmx
from pysdmx.io.json.sdmxjson2.reader.structure import read as read_structure_message
from pysdmx.io.pd import PandasDataset
from pysdmx.model import (
    AvailabilityConstraint,
    Dataflow,
    DataStructureDefinition,
    Schema,
)
from pysdmx.model.dataset import ActionType
from pysdmx.model.message import StructureMessage

logger = logging.getLogger(__name__)

#: Top-level ``data`` arrays of a structure message that the client consumes.
CONSUMED_STRUCTURE_ARRAYS: frozenset[str] = frozenset(
    {
        "dataflows",
        "dataStructures",
        "codelists",
        "conceptSchemes",
        "agencySchemes",
        "categorySchemes",
        "categorisations",
        "dataConstraints",
    }
)

#: Attachment level pysdmx uses for dataset-level attributes.
_DATASET_LEVEL: str = "D"

#: The annotation an availability constraint carries its observation count in.
_OBS_COUNT_ANNOTATION: str = "obs_count"

#: The annotation type pysdmx reads the availability counts from.
_METRICS_ANNOTATION_TYPE: str = "sdmx_metrics"


def keep_structure_arrays(
    body: bytes, keep: frozenset[str] = CONSUMED_STRUCTURE_ARRAYS
) -> bytes:
    """Remove every ``data.*`` array of a structure message not named in ``keep``.

    Args:
        body: A raw SDMX-JSON structure message.
        keep: Names of the arrays to retain.

    Returns:
        The re-serialised message; unchanged if ``data`` is not an object.

    Raises:
        Invalid: If ``body`` is not JSON, including when it is not decodable as
            UTF-8.
    """
    try:
        decoded: object = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise Invalid("Not a JSON structure message", str(exc)) from exc
    if not isinstance(decoded, dict):
        return body
    data = decoded.get("data")
    if not isinstance(data, dict):
        return body
    dropped = sorted(name for name in data if name not in keep)
    if dropped:
        logger.warning(
            "Dropped %d structure array(s) the client cannot decode: %s",
            len(dropped),
            ", ".join(dropped),
        )
    decoded["data"] = {name: value for name, value in data.items() if name in keep}
    # WORKAROUND(P-23): one unnamed dataflow prevents pysdmx reading the list.
    flows = decoded["data"].get("dataflows")
    if isinstance(flows, list):
        for flow in flows:
            if not isinstance(flow, dict) or "name" in flow or "names" in flow:
                continue
            identifier = flow.get("id")
            if isinstance(identifier, str) and identifier:
                flow["name"] = identifier
                logger.warning(
                    "Using id as name for unnamed dataflow %s:%s(%s)",
                    flow.get("agencyID"),
                    identifier,
                    flow.get("version"),
                )
    return json.dumps(decoded).encode("utf-8")


def read_structures(body: bytes, *, validate: bool) -> StructureMessage:
    """Parse an SDMX-JSON structure message with pysdmx.

    Args:
        body: The raw message.
        validate: Run pysdmx's JSON-schema validation first.

    Returns:
        The parsed message; its ``get_*`` methods expose the artefacts.

    Raises:
        Invalid: If the body is empty or pysdmx cannot parse it.
    """
    if not body.strip():
        raise Invalid("Empty structure response")
    return read_sdmx(BytesIO(body), validate=validate)


def read_availability(body: bytes, *, validate: bool) -> AvailabilityConstraint:
    """Parse an SDMX-JSON availability message with pysdmx.

    An availability message is a structure message holding one data constraint
    with role ``Actual``, which pysdmx models as an ``AvailabilityConstraint``.

    Args:
        body: The raw message.
        validate: Run pysdmx's JSON-schema validation first.

    Returns:
        The constraint: the observation count, and the cube region listing the
        values and the time range that hold data.

    Raises:
        Invalid: If the body is empty or not UTF-8, if pysdmx cannot parse it,
            or if it does not hold exactly one availability constraint.
    """
    if not body.strip():
        raise Invalid("Empty availability response")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Invalid("Availability response is not UTF-8", str(exc)) from exc
    # WORKAROUND(P-03, D-32): read_sdmx recognises a message by its schema URL
    # alone, and xcore's availability messages name a data schema. The client
    # asked for SDMX-JSON, so it reads the answer with pysdmx's reader for it.
    message = read_structure_message(text, validate=validate)
    constraints = message.get_availability_constraints()
    if len(constraints) != 1:
        raise Invalid(
            "Expected exactly one availability constraint",
            f"Found {len(constraints)} data constraint(s) with role Actual",
        )
    return constraints[0]


def repair_availability(body: bytes) -> bytes:
    """Bring an xcore availability message in line with SDMX-JSON 2.0.0.

    Two things are repaired, each only where it is needed:

    - a cube region that says whether it is included with ``isIncluded`` alone
      gets the normative ``include``;
    - a result that matched nothing loses its key values, which xcore fills
      with empty value lists and a 1970 time range.

    Args:
        body: The raw availability message.

    Returns:
        The repaired message, or ``body`` itself when there is nothing to
        repair or it is not a data-constraint message. Such a body is left for
        :func:`read_availability` to report.
    """
    try:
        decoded: object = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return body
    data = decoded.get("data") if isinstance(decoded, dict) else None
    constraints = data.get("dataConstraints") if isinstance(data, dict) else None
    if not isinstance(constraints, list):
        return body
    repaired = False
    for constraint in constraints:
        if not isinstance(constraint, dict):
            continue
        regions = constraint.get("cubeRegions")
        if not isinstance(regions, list):
            continue
        matched_nothing = _matched_nothing(constraint)
        for region in regions:
            if isinstance(region, dict) and _repair_region(region, matched_nothing):
                repaired = True
    return json.dumps(decoded).encode("utf-8") if repaired else body


def _matched_nothing(constraint: dict[str, object]) -> bool:
    """Whether a constraint's observation count is zero."""
    annotations = constraint.get("annotations")
    if not isinstance(annotations, list):
        return False
    for annotation in annotations:
        if not isinstance(annotation, dict):
            continue
        if annotation.get("id") != _OBS_COUNT_ANNOTATION:
            continue
        if annotation.get("type") != _METRICS_ANNOTATION_TYPE:
            continue
        title = annotation.get("title")
        if isinstance(title, str) and title.isdecimal() and int(title) == 0:
            return True
    return False


def _repair_region(region: dict[str, object], matched_nothing: bool) -> bool:
    """Repair one cube region in place; say whether anything changed."""
    changed = False
    # WORKAROUND(D-42): ``include`` is normative; xcore sometimes sends only
    # ``isIncluded``, which pysdmx does not read.
    included = region.get("isIncluded")
    if region.get("include") is None and isinstance(included, bool):
        region["include"] = included
        changed = True
    # WORKAROUND(D-41, D-49): an empty result lists every dimension with no
    # value, which the schema forbids, and pins the time range to the 1970
    # epoch. Neither is coverage: an empty result has no key values.
    if matched_nothing and region.get("keyValues") != []:
        region["keyValues"] = []
        changed = True
    return changed


def dataflow_schema(message: StructureMessage) -> tuple[Dataflow, Schema]:
    """Build the dataflow-context schema from a ``references=descendants`` message.

    Args:
        message: A structure message holding exactly one dataflow and the data
            structure it references.

    Returns:
        The dataflow and a schema whose ``context`` is ``"dataflow"``, so that
        ``short_urn`` reads ``Dataflow=AGENCY:ID(VERSION)``.

    Raises:
        Invalid: If the message holds no dataflow, several, or one whose data
            structure was not returned with it.
    """
    dataflows = message.get_dataflows()
    if len(dataflows) != 1:
        raise Invalid("Expected exactly one dataflow", f"Found {len(dataflows)}")
    dataflow = dataflows[0]
    structure = dataflow.structure
    if not isinstance(structure, DataStructureDefinition):
        raise Invalid(
            "Data structure missing from the message",
            f"{dataflow.short_urn} references {structure!r}, which was not returned",
        )
    agency = dataflow.agency if isinstance(dataflow.agency, str) else dataflow.agency.id
    base = structure.to_schema()
    schema = Schema(
        context="dataflow",
        agency=agency,
        id=dataflow.id,
        components=base.components,
        version=dataflow.version,
        artefacts=base.artefacts,
        name=dataflow.name,
    )
    return dataflow, schema


def is_empty_data(body: bytes) -> bool:
    """Whether a data response is nothing, or an SDMX-CSV header with no rows.

    Anything else, including a one-line body that is not a CSV header, is left
    to the readers, so a stray text body raises instead of becoming an empty
    dataset.

    Args:
        body: The raw data response.

    Returns:
        ``True`` when there is nothing to parse.
    """
    text = body.decode("utf-8-sig", errors="replace").strip()
    if not text:
        return True
    lines = [line for line in text.splitlines() if line.strip()]
    header = lines[0]
    is_csv_header = header.startswith("DATAFLOW,") or (
        header.startswith("STRUCTURE,") and "STRUCTURE_ID" in header
    )
    return is_csv_header and len(lines) == 1


def empty_dataset(schema: Schema) -> PandasDataset:
    """An empty dataset typed by ``schema``, shaped like pysdmx's own output.

    Args:
        schema: The dataflow schema.

    Returns:
        A dataset with zero rows, one column per component except the
        dataset-level attributes, which sit in ``attributes`` with ``None``.
    """
    dataset_level = [
        c.id
        for c in schema.components.attributes
        if c.attachment_level == _DATASET_LEVEL
    ]
    columns = [c.id for c in schema.components if c.id not in dataset_level]
    # Object dtype is only the pre-cast input: PandasDataset.__post_init__
    # applies the schema's PyArrow dtypes, the same cast read_dataset triggers.
    frame = pd.DataFrame({name: pd.Series(dtype="object") for name in columns})
    return PandasDataset(
        structure=schema,
        data=frame,
        attributes=dict.fromkeys(dataset_level),
        action=ActionType.Information,
    )


def read_dataset(body: bytes, *, schema: Schema) -> PandasDataset:
    """Parse a data response into one schema-typed dataset.

    Setting the dataset's structure to ``schema`` casts every column to the
    schema's data type; dataset-level attributes then move into ``attributes``
    when their value is the same on every row.

    Args:
        body: The raw data message, in any format pysdmx reads.
        schema: The dataflow schema.

    Returns:
        The dataset; an empty response yields zero rows with the schema's columns.

    Raises:
        PysdmxError: If pysdmx cannot parse the body, or it holds several
            datasets.
    """
    # WORKAROUND(P-06): pysdmx rejects a header-only SDMX-CSV file.
    if is_empty_data(body):
        return empty_dataset(schema)
    try:
        datasets = read_sdmx(BytesIO(body)).data or []
    except pd.errors.ParserError as exc:
        # WORKAROUND(P-22): pysdmx lets pandas' own error out for an SDMX-CSV
        # body whose rows do not match its header, instead of raising Invalid.
        raise Invalid("Cannot parse the SDMX-CSV body", str(exc)) from exc
    if len(datasets) != 1:
        raise Invalid("Expected exactly one dataset", f"Found {len(datasets)}")
    dataset = datasets[0]
    if not isinstance(dataset, PandasDataset):
        raise Invalid("Unexpected dataset type", type(dataset).__name__)
    dataset.structure = schema
    _hoist_dataset_attributes(dataset, schema)
    return dataset


def _hoist_dataset_attributes(dataset: PandasDataset, schema: Schema) -> None:
    """Move constant dataset-level attributes from columns into ``attributes``.

    pysdmx's ``get_datasets`` keeps the first value of such a column and drops
    the rest without checking that they agree. Here a column whose values vary
    stays in the frame and is logged.

    Every dataset-level attribute appears in ``attributes``, so the key set is
    the same whatever the data holds. ``None`` means no single value applies:
    the attribute was absent from the response, blank on every row, or varies
    per row. Only in that last case is its column still in the frame.
    """
    # WORKAROUND(D-53, P-11): xcore declares SOURCE at dataflow level but sends
    # one value per year, and pysdmx would silently keep only the first.
    hoisted: dict[str, str | None] = {}
    for component in schema.components.attributes:
        if component.attachment_level != _DATASET_LEVEL:
            continue
        if component.id not in dataset.data.columns:
            hoisted[component.id] = None
            continue
        column = dataset.data[component.id]
        # SDMX-CSV blanks arrive as "" on string columns: treat them as missing.
        distinct = [value for value in column.dropna().unique() if value != ""]
        if len(distinct) > 1:
            logger.warning(
                "%s: %s is declared at dataset level but has %d distinct values; "
                "it stays a column of .data and its .attributes entry is None",
                schema.short_urn,
                component.id,
                len(distinct),
            )
            hoisted[component.id] = None
            continue
        hoisted[component.id] = str(distinct[0]) if len(distinct) == 1 else None
        dataset.data = dataset.data.drop(columns=[component.id])
    dataset.attributes = hoisted
