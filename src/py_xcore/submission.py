"""What a structure write returns: the service's answer, as received."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SubmissionReceipt:
    """The answer to a successful structure write.

    SDMX-REST answers every write with a ``SubmitStructureResponse`` naming the
    outcome per artefact, but services differ in its format, and xcore's has
    not been recorded yet. The receipt therefore keeps what every service
    sends: the status, and what the service said.

    Attributes:
        status_code: ``201`` for a creation, ``200`` for a replacement or a
            deletion; a service may use either for a submission that replaced
            what it held.
        url: The URL the write was sent to.
        server_message: What the service answered, extracted by the same
            tolerant parser as error messages, or ``None`` for an empty body.
    """

    status_code: int
    url: str
    server_message: str | None
