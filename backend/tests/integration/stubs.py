"""Pipeline runner stubs for tests."""

from decimal import Decimal
from pathlib import Path

from qurylys.jobs.runner import (
    EvidenceOutput,
    FieldOutput,
    PageOutput,
    PipelineOutput,
    TransientPipelineError,
)


def sample_output(
    amount: str = "1250000.0000", stage_errors: dict[str, str] | None = None
) -> PipelineOutput:
    return PipelineOutput(
        pages=(PageOutput(1, Decimal("595.00"), Decimal("842.00"), 0, True, 5),),
        fields=(
            FieldOutput(
                field_name="total_amount",
                value_type="decimal",
                raw_value="1 250 000,00 тенге",
                normalized_value=amount,
                normalized_decimal=Decimal(amount),
                rule_id="contract.amount.v1",
                evidence=(
                    EvidenceOutput(
                        1,
                        (Decimal("72"), Decimal("90"), Decimal("200"), Decimal("104")),
                        "1 250 000,00",
                    ),
                ),
            ),
            FieldOutput(
                field_name="contract_number",
                value_type="string",
                raw_value="№ 12/24",
                normalized_value="12/24",
            ),
        ),
        pipeline_version="test-1",
        doc_type="contract",
        language="ru",
        stage_timings={"inspect": 12, "text": 140, "extract": 5},
        stage_errors=stage_errors or {},
    )


class StubRunner:
    def __init__(self, output: PipelineOutput | None = None) -> None:
        self.output = output or sample_output()
        self.calls = 0

    def run(self, pdf_path: Path) -> PipelineOutput:
        assert pdf_path.is_file()
        self.calls += 1
        return self.output


class FlakyRunner(StubRunner):
    def __init__(self, failures: int) -> None:
        super().__init__()
        self.failures = failures

    def run(self, pdf_path: Path) -> PipelineOutput:
        if self.calls < self.failures:
            self.calls += 1
            raise TransientPipelineError("timeout", "model timed out")
        return super().run(pdf_path)
