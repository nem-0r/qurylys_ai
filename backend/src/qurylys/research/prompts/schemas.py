"""Output schemas for Path A extraction, generated from Pydantic models.

The shapes match what `evaluation.scoring.parse_output` consumes: a contract is one JSON
object with the 7 fields of RESEARCH_DESIGN 3.1; a BoQ is an object with a `lines` array of
objects carrying the 6 line fields. Values are strings (or null when absent); numeric JSON
values are tolerated by the scorer but the schema asks for strings so that formatting is
never altered by the model.
"""

from typing import Any

from pydantic import BaseModel, Field


class ContractExtraction(BaseModel):
    contract_number: str | None = Field(
        default=None, description="Contract number exactly as written, without the word 'No'."
    )
    contract_date: str | None = Field(
        default=None, description="Date of signing in ISO format YYYY-MM-DD."
    )
    customer: str | None = Field(
        default=None, description="Customer (client) party name with its legal form."
    )
    contractor: str | None = Field(
        default=None, description="Contractor party name with its legal form."
    )
    total_amount: str | None = Field(
        default=None,
        description="Total contract price as a plain decimal number: digits and one '.', "
        "no spaces, no currency.",
    )
    currency: str | None = Field(default=None, description="ISO 4217 currency code, e.g. KZT.")
    completion_deadline: str | None = Field(
        default=None,
        description="Completion deadline as written in the document: a date in ISO format "
        "YYYY-MM-DD or a duration such as '90 calendar days'.",
    )


class BoqLine(BaseModel):
    item_code: str | None = Field(default=None, description="Item code / position number.")
    description: str | None = Field(default=None, description="Work or material description.")
    unit: str | None = Field(default=None, description="Unit of measure exactly as written.")
    quantity: str | None = Field(default=None, description="Quantity as a plain decimal number.")
    unit_price: str | None = Field(
        default=None, description="Unit price as a plain decimal number."
    )
    line_total: str | None = Field(
        default=None, description="Line total as a plain decimal number."
    )


class BoqExtraction(BaseModel):
    lines: list[BoqLine] = Field(description="One entry per line of the bill of quantities.")


_MODELS: dict[str, type[BaseModel]] = {"contract": ContractExtraction, "boq": BoqExtraction}


def build_output_schema() -> dict[str, Any]:
    """{doc_type: JSON Schema}. Deterministic: this dict is hashed by the freeze."""
    return {doc_type: model.model_json_schema() for doc_type, model in _MODELS.items()}


def validate_output(doc_type: str, parsed: dict[str, Any]) -> str | None:
    """Structural check used by the runner (mirrors `scoring.parse_output`): message or None.

    Missing keys and null values are legitimate ("absent"); only a wrong container is an error.
    """
    if doc_type == "boq":
        lines = parsed.get("lines")
        if not isinstance(lines, list) or not all(isinstance(x, dict) for x in lines):
            return "BoQ output must be an object with a 'lines' array of objects"
    return None
