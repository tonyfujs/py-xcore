"""pysdmx artefacts -> the bytes of an SDMX-JSON 2.0.0 structure message.

The mirror of :mod:`py_xcore._decode`. Everything here is valid for any
SDMX-REST service: :func:`add_localised_text` is applied by the xcore profile
only.
"""

from __future__ import annotations

import json
import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime

from pysdmx.api.qb import StructureQuery
from pysdmx.errors import Invalid
from pysdmx.io import write_sdmx
from pysdmx.io.format import Format
from pysdmx.model import Agency, DataStructureDefinition, Organisation

# WORKAROUND(P-19): the base class of every artefact a structure message can
# carry is not exported from pysdmx.model; the client imports it from here.
from pysdmx.model.__base import MaintainableArtefact as MaintainableArtefact
from pysdmx.model.message import Header

#: The format structures are submitted in.
STRUCTURE_FORMAT: Format = Format.STRUCTURE_SDMX_JSON_2_0_0


def structure_message(artefacts: Sequence[MaintainableArtefact]) -> bytes:
    """Serialise artefacts as one SDMX-JSON 2.0.0 structure message.

    Args:
        artefacts: The artefacts to submit, of any types.

    Returns:
        The message, UTF-8 encoded.

    Raises:
        ValueError: If ``artefacts`` is empty or names one artefact twice, if a
            component of a DSD would lose its enumeration, or if pysdmx cannot
            write an artefact.
    """
    if not artefacts:
        raise ValueError("a structure submission needs at least one artefact")
    urns = [artefact.short_urn for artefact in artefacts]
    repeated = sorted(urn for urn, count in Counter(urns).items() if count > 1)
    if repeated:
        raise ValueError(
            f"{', '.join(repeated)} is given twice; submit each artefact once"
        )
    for artefact in artefacts:
        _check_enumerations(artefact)
    # WORKAROUND(P-14): pysdmx's Header defaults are fixed at import, so every
    # default header of a process carries the same id and preparation time.
    header = Header(
        id=str(uuid.uuid4()),
        prepared=datetime.now(UTC),
        sender=Organisation(id=agency_id(artefacts[0])),
    )
    try:
        # WORKAROUND(P-15): the writer refuses a tuple, with a message that
        # blames the artefacts rather than the container.
        text = write_sdmx(
            list(artefacts), STRUCTURE_FORMAT, prettyprint=False, header=header
        )
    except Invalid as exc:
        raise ValueError(f"pysdmx cannot write {', '.join(urns)}: {exc}") from exc
    if text is None:  # pragma: no cover - only None when writing to a file
        raise RuntimeError("pysdmx returned no structure message")
    doc = json.loads(text)
    data = doc["data"]
    _drop_empty_groups(data)
    written = sum(len(items) for items in data.values())
    # WORKAROUND(P-15): an artefact type the writer has no serialiser for is
    # dropped from the message without an error.
    if written != len(artefacts):
        raise ValueError(
            f"pysdmx wrote {written} of the {len(artefacts)} artefacts given; "
            "its SDMX-JSON 2.0.0 writer cannot serialise one of these types: "
            f"{', '.join(sorted({type(a).__name__ for a in artefacts}))}"
        )
    return _dumps(doc)


def resource_type(artefact: MaintainableArtefact) -> str:
    """The SDMX-REST resource type of an artefact, e.g. ``datastructure``.

    Args:
        artefact: The artefact.

    Returns:
        The resource type, as it appears in a ``/structure`` path.

    Raises:
        ValueError: If pysdmx knows no SDMX-REST resource for the artefact's
            class.
    """
    try:
        query = StructureQuery.from_ref(artefact.short_urn)
    except Invalid as exc:
        raise ValueError(
            f"{artefact.short_urn} has no SDMX-REST resource type pysdmx knows"
        ) from exc
    return query.artefact_type.value


def add_localised_text(body: bytes, language: str) -> bytes:
    """Give every ``name`` and ``description`` its localised map.

    SDMX-JSON carries a name twice: ``name``, one string in the reader's
    best-matching language, and ``names``, every translation keyed by language.
    pysdmx writes only ``name`` (P-16). This copies each ``name`` into
    ``names``, and each ``description`` into ``descriptions``, under
    ``language``, wherever the map is absent. The header is left alone.

    Args:
        body: A structure message, as :func:`structure_message` returns it.
        language: The language code to file the text under, e.g. ``en``.

    Returns:
        The message with the maps added.
    """
    doc: object = json.loads(body)
    if isinstance(doc, dict) and "data" in doc:
        doc = {**doc, "data": _localise(doc["data"], language)}
    return _dumps(doc)


def _check_enumerations(artefact: MaintainableArtefact) -> None:
    if not isinstance(artefact, DataStructureDefinition):
        return
    for component in artefact.components:
        # WORKAROUND(P-17): the writer takes a component's enumeration from
        # local_enum_ref only; a codelist given as local_codes alone is dropped
        # and the component is written uncoded.
        if component.local_codes is not None and not component.local_enum_ref:
            raise ValueError(
                f"{artefact.short_urn}: component {component.id} has local_codes "
                "but no local_enum_ref, and pysdmx writes the enumeration from "
                "local_enum_ref only; set it to the URN of "
                f"{component.local_codes.short_urn}"
            )


def agency_id(artefact: MaintainableArtefact) -> str:
    """The id of an artefact's maintenance agency, whether held as text or object.

    Args:
        artefact: The artefact.

    Returns:
        The agency id, e.g. ``PYXCORE_TEST``.
    """
    agency = artefact.agency
    return agency.id if isinstance(agency, Agency) else agency


def _drop_empty_groups(data: dict[str, list[dict[str, object]]]) -> None:
    for structure in data.get("dataStructures", []):
        components = structure.get("dataStructureComponents")
        # WORKAROUND(P-13): the writer emits "groups": [] for a DSD without
        # groups, which SDMX-JSON 2.0.0 forbids (minItems: 1).
        if isinstance(components, dict) and components.get("groups") == []:
            del components["groups"]


def _localise(value: object, language: str) -> object:
    if isinstance(value, list):
        return [_localise(item, language) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: _localise(item, language) for key, item in value.items()}
    for single, plural in (("name", "names"), ("description", "descriptions")):
        text = result.get(single)
        if isinstance(text, str) and plural not in result:
            result[plural] = {language: text}
    return result


def _dumps(doc: object) -> bytes:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
