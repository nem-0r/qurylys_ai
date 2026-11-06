"""Bounded package-check inputs; these are user-defined inventories."""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Kind = Literal["contract", "boq", "drawing", "specification", "unknown"]
KnownKind = Literal["contract", "boq", "drawing", "specification"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Item(Input):
    kind: KnownKind
    label: Name
    min_count: int = Field(default=1, ge=1, le=20)


class TemplateInput(Input):
    name: Name
    source: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    items: list[Item] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def distinct_kinds(self) -> "TemplateInput":
        if len({item.kind for item in self.items}) != len(self.items):
            raise ValueError("each document kind may occur only once")
        return self


class RunInput(Input):
    template_id: uuid.UUID | None = None


class DecisionInput(Input):
    expected_seq: int = Field(ge=0)
    action: Literal["confirm", "reclassify", "dismiss"]
    classification: Kind | None = None
    actor: Name = "local"
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None

    @model_validator(mode="after")
    def classification_for_action(self) -> "DecisionInput":
        if (self.action == "reclassify") != (self.classification is not None):
            raise ValueError("classification is required only for reclassify")
        return self
