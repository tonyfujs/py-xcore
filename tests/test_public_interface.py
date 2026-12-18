"""The public interface matches its recorded copy and its page.

``user_guide/04-public-interface.qmd`` lists what code built on this package
may rely on. The constants below are a copy of that interface as the code
defines it. A test here fails when the code and the copy differ, which is the
moment to decide whether the change is breaking.

When one fails on purpose:

1. Update the constant, and the page.
2. If code using the old interface can break (a name, argument or field gone
   or renamed, a default or a type changed, an error moved out of its class),
   mark the commit ``!`` or give it a ``BREAKING CHANGE:`` footer that says
   what to do instead. An addition is not breaking.
"""

import dataclasses
import enum
import inspect
import re

import pytest

import py_xcore
from py_xcore import (
    SdmxClient,
    ServiceError,
    SubmissionReceipt,
    UnknownCodeError,
    XcoreClient,
)
from tests.fixtures.fxtr_openapi import REPO_ROOT

PAGE = REPO_ROOT / "user_guide" / "04-public-interface.qmd"

CHANGED = (
    "The public interface changed. Update this file and "
    "user_guide/04-public-interface.qmd, and mark the commit as breaking "
    "unless the change only adds something (see this module's docstring)."
)

NAMES = [
    "ApiVersion",
    "AvailabilityConstraint",
    "Codelist",
    "DataFormat",
    "DataStructureDefinition",
    "Dataflow",
    "PandasDataset",
    "PyXcoreError",
    "QueryError",
    "Schema",
    "SdmxClient",
    "ServiceBadRequestError",
    "ServiceConflictError",
    "ServiceError",
    "ServiceForbiddenError",
    "ServiceInternalError",
    "ServiceNotFoundError",
    "ServiceNotImplementedError",
    "ServicePartialSuccessError",
    "ServiceUnauthorizedError",
    "ServiceUnavailableError",
    "StructureMessage",
    "SubmissionReceipt",
    "UnknownCodeError",
    "XcoreClient",
    "__version__",
]

#: ``*`` opens the keyword-only arguments, as in a ``def``.
CONSTRUCTOR_TAIL = (
    "data_format: DataFormat = DataFormat.SDMX_CSV_2_0_0, validate: bool = False, "
    "timeout: float = 60.0, http_client: httpx.Client | None = None"
)
SIGNATURES = {
    "SdmxClient": (
        "(base_url: str, *, api_version: ApiVersion = ApiVersion.V2_0_0, "
        f"{CONSTRUCTOR_TAIL}) -> None"
    ),
    "XcoreClient": (
        "(base_url: str, *, api_version: ApiVersion = ApiVersion.V2_2_2, "
        f"{CONSTRUCTOR_TAIL}, api_key: str | None = None) -> None"
    ),
    "UnknownCodeError": (
        "(message: str, *, component: str, codes: tuple[str, ...]) -> None"
    ),
    "ServiceError": (
        "(message: str, *, url: str, status_code: int | None = None, "
        "server_message: str | None = None) -> None"
    ),
    "close": "() -> None",
    "get_dataflows": "(agency: str = '*') -> list[Dataflow]",
    "get_dataflow": (
        "(agency: str, resource_id: str, version: str | None = None) -> Dataflow"
    ),
    "get_data_structure": (
        "(agency: str, resource_id: str, version: str | None = None) "
        "-> DataStructureDefinition"
    ),
    "get_codelist": (
        "(agency: str, resource_id: str, version: str | None = None) -> Codelist"
    ),
    "get_schema": (
        "(agency: str, resource_id: str, version: str | None = None) -> Schema"
    ),
    "get_structures": (
        "(artefact_type: str, agency: str = '*', resource_id: str = '*', "
        "version: str | None = None, *, references: str = 'none', "
        "detail: str = 'full') -> StructureMessage"
    ),
    "get_availability": (
        "(agency: str, resource_id: str, version: str | None = None, *, "
        "key: str | None = None, filters: Filters | None = None, "
        "start_period: str | None = None, end_period: str | None = None, "
        "updated_after: datetime | None = None, component_id: str | None = None, "
        "mode: Literal['exact', 'available'] = 'exact') -> AvailabilityConstraint"
    ),
    "get_data": (
        "(agency: str, resource_id: str, version: str | None = None, *, "
        "key: str | None = None, filters: Filters | None = None, "
        "start_period: str | None = None, end_period: str | None = None, "
        "updated_after: datetime | None = None, as_of: datetime | None = None, "
        "first_n_observations: int | None = None, "
        "last_n_observations: int | None = None, "
        "attributes: str | Sequence[str] = 'dsd', "
        "measures: str | Sequence[str] = 'all', limit: int | None = None, "
        "offset: int | None = None) -> PandasDataset"
    ),
    "submit_structures": (
        "(artefacts: Sequence[MaintainableArtefact]) -> SubmissionReceipt"
    ),
    "replace_structure": "(artefact: MaintainableArtefact) -> SubmissionReceipt",
    "delete_structure": (
        "(artefact_type: str, agency: str, resource_id: str, version: str) "
        "-> SubmissionReceipt"
    ),
}
CONSTRUCTED = [SdmxClient, XcoreClient, ServiceError, UnknownCodeError]
METHODS = sorted(set(SIGNATURES) - {cls.__name__ for cls in CONSTRUCTED})

CLIENT_ATTRIBUTES = ["api_version", "data_format", "validate"]

RECEIPT_FIELDS = {
    "status_code": "int",
    "url": "str",
    "server_message": "str | None",
}

SERVICE_ERROR_ATTRIBUTES = ["status_code", "url", "server_message"]

UNKNOWN_CODE_ERROR_ATTRIBUTES = ["component", "codes"]

#: The classes each error is declared with. What they inherit in turn follows.
ERROR_BASES = {
    "PyXcoreError": ["Exception"],
    "QueryError": ["PyXcoreError", "Invalid", "ValueError"],
    "UnknownCodeError": ["QueryError"],
    "ServiceError": ["PyXcoreError", "PysdmxError"],
    "ServiceNotFoundError": ["ServiceError", "NotFound"],
    "ServiceBadRequestError": ["ServiceError", "Invalid"],
    "ServiceUnauthorizedError": ["ServiceBadRequestError", "Unauthorized"],
    "ServiceForbiddenError": ["ServiceBadRequestError"],
    "ServiceConflictError": ["ServiceBadRequestError"],
    "ServicePartialSuccessError": ["ServiceError"],
    "ServiceNotImplementedError": ["ServiceError", "NotImplemented"],
    "ServiceInternalError": ["ServiceError", "InternalError"],
    "ServiceUnavailableError": ["ServiceError", "Unavailable"],
}


def _default(value: object) -> str:
    if isinstance(value, enum.Enum):
        return f"{type(value).__name__}.{value.name}"
    return repr(value)


def describe(function: object) -> str:
    """Render a callable's signature the way the constants above write it.

    ``self`` is left out, an enum default is written by name, and annotations
    are the source text (every module here postpones their evaluation).

    Raises:
        TypeError: If ``function`` is not callable.
    """
    if not callable(function):
        raise TypeError(f"{function!r} is not callable")
    signature = inspect.signature(function)
    parts: list[str] = []
    keyword_only_open = False
    for parameter in signature.parameters.values():
        if parameter.name == "self":
            continue
        if parameter.kind is inspect.Parameter.KEYWORD_ONLY and not keyword_only_open:
            parts.append("*")
            keyword_only_open = True
        text = f"{parameter.name}: {parameter.annotation}"
        if parameter.default is not inspect.Parameter.empty:
            text += f" = {_default(parameter.default)}"
        parts.append(text)
    return f"({', '.join(parts)}) -> {signature.return_annotation}"


def summarise(function: object) -> str:
    """Render a callable's arguments the way the page writes them.

    Names and defaults only, with strings in double quotes.

    Raises:
        TypeError: If ``function`` is not callable.
    """
    if not callable(function):
        raise TypeError(f"{function!r} is not callable")
    parts: list[str] = []
    keyword_only_open = False
    for parameter in inspect.signature(function).parameters.values():
        if parameter.name == "self":
            continue
        if parameter.kind is inspect.Parameter.KEYWORD_ONLY and not keyword_only_open:
            parts.append("*")
            keyword_only_open = True
        text = parameter.name
        if parameter.default is not inspect.Parameter.empty:
            text += "=" + _default(parameter.default).replace("'", '"')
        parts.append(text)
    return f"({', '.join(parts)})"


def public_methods(cls: type) -> list[str]:
    return sorted(
        name
        for name, _ in inspect.getmembers(cls, inspect.isfunction)
        if not name.startswith("_")
    )


def page_code_spans() -> str:
    """Everything the page writes as code, joined into one string."""
    text = PAGE.read_text(encoding="utf-8")
    blocks = re.findall(r"```.*?```", text, re.DOTALL)
    spans = re.findall(r"`([^`\n]+)`", re.sub(r"```.*?```", "", text, flags=re.DOTALL))
    return "\n".join([*blocks, *spans])


class TestDescribe:
    def test_describe_writes_keyword_only_arguments_after_a_star(self):
        def sample(a: "int", *, b: "str" = "x") -> "None": ...

        assert describe(sample) == "(a: int, *, b: str = 'x') -> None"

    def test_describe_writes_an_enum_default_by_name(self):
        class Colour(enum.Enum):
            RED = 1

        def sample(c: "Colour" = Colour.RED) -> "None": ...

        assert describe(sample) == "(c: Colour = Colour.RED) -> None"

    def test_describe_rejects_what_is_not_callable(self):
        with pytest.raises(TypeError, match="is not callable"):
            describe(3)


class TestSummarise:
    def test_summarise_keeps_names_and_defaults_only(self):
        def sample(a: "int", *, b: "str" = "x") -> "None": ...

        assert summarise(sample) == '(a, *, b="x")'

    def test_summarise_rejects_what_is_not_callable(self):
        with pytest.raises(TypeError, match="is not callable"):
            summarise(3)


class TestRecordedInterface:
    def test_exported_names_are_the_recorded_ones(self):
        assert sorted(py_xcore.__all__) == sorted(NAMES), CHANGED

    def test_every_exported_name_exists(self):
        missing = [name for name in NAMES if not hasattr(py_xcore, name)]
        assert not missing, missing

    @pytest.mark.parametrize("cls", [SdmxClient, XcoreClient])
    def test_client_methods_are_the_recorded_ones(self, cls):
        assert public_methods(cls) == METHODS, CHANGED

    @pytest.mark.parametrize("cls", [SdmxClient, XcoreClient])
    @pytest.mark.parametrize("method", METHODS)
    def test_method_signature_is_the_recorded_one(self, cls, method):
        assert describe(getattr(cls, method)) == SIGNATURES[method], CHANGED

    @pytest.mark.parametrize("cls", CONSTRUCTED)
    def test_constructor_signature_is_the_recorded_one(self, cls):
        assert describe(cls.__init__) == SIGNATURES[cls.__name__], CHANGED

    @pytest.mark.parametrize("attribute", CLIENT_ATTRIBUTES)
    def test_client_keeps_its_recorded_attributes(self, attribute):
        client = XcoreClient("https://example.org/sdmx")
        try:
            assert hasattr(client, attribute), CHANGED
        finally:
            client.close()

    def test_receipt_fields_are_the_recorded_ones(self):
        fields = {
            field.name: field.type for field in dataclasses.fields(SubmissionReceipt)
        }
        assert fields == RECEIPT_FIELDS, CHANGED

    @pytest.mark.parametrize("attribute", SERVICE_ERROR_ATTRIBUTES)
    def test_service_error_keeps_its_recorded_attributes(self, attribute):
        error = ServiceError("failed", url="https://example.org/sdmx")
        assert hasattr(error, attribute), CHANGED

    @pytest.mark.parametrize("attribute", UNKNOWN_CODE_ERROR_ATTRIBUTES)
    def test_unknown_code_error_keeps_its_recorded_attributes(self, attribute):
        error = UnknownCodeError("unknown", component="REF_AREA", codes=("XXX",))
        assert hasattr(error, attribute), CHANGED

    def test_recorded_errors_are_the_exported_ones(self):
        exported = sorted(
            name
            for name in py_xcore.__all__
            if isinstance(getattr(py_xcore, name), type)
            and issubclass(getattr(py_xcore, name), Exception)
        )
        assert exported == sorted(ERROR_BASES), CHANGED

    @pytest.mark.parametrize("name", sorted(ERROR_BASES))
    def test_error_bases_are_the_recorded_ones(self, name):
        bases = [base.__name__ for base in getattr(py_xcore, name).__bases__]
        assert bases == ERROR_BASES[name], CHANGED


class TestPage:
    @pytest.mark.parametrize(
        "name",
        [
            *NAMES,
            *METHODS,
            *CLIENT_ATTRIBUTES,
            *RECEIPT_FIELDS,
            *SERVICE_ERROR_ATTRIBUTES,
            *UNKNOWN_CODE_ERROR_ATTRIBUTES,
        ],
    )
    def test_page_names_everything_recorded(self, name):
        assert re.search(rf"\b{re.escape(name)}\b", page_code_spans()), (
            f"{PAGE.name} does not mention {name}"
        )

    @pytest.mark.parametrize("method", METHODS)
    def test_page_writes_each_method_with_its_arguments_and_defaults(self, method):
        recorded = summarise(getattr(SdmxClient, method))
        assert f"`{method}{recorded}`" in PAGE.read_text(encoding="utf-8"), (
            f"{PAGE.name} does not write {method}{recorded}"
        )
