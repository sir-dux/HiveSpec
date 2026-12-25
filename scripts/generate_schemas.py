import json
from pathlib import Path

from pydantic import BaseModel

from axiom_hive.schemas import (
    CodeGenerationRequest,
    EvaluationRequest,
    HypothesisRecord,
    ProjectRequirements,
    SourceIndexRecord,
    StructuredFailure,
    WorkflowDefinition,
)

SCHEMAS: dict[str, type[BaseModel]] = {
    "project-requirements.schema.json": ProjectRequirements,
    "code-generation.schema.json": CodeGenerationRequest,
    "workflow.schema.json": WorkflowDefinition,
    "evaluation.schema.json": EvaluationRequest,
    "source-index.schema.json": SourceIndexRecord,
    "hypothesis.schema.json": HypothesisRecord,
    "structured-failure.schema.json": StructuredFailure,
}


def main() -> None:
    output_dir = Path(__file__).resolve().parents[1] / "schemas"
    output_dir.mkdir(exist_ok=True)
    for filename, model in SCHEMAS.items():
        schema = model.model_json_schema(mode="validation")
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = f"https://axiom-hive.local/schemas/{filename}"
        (output_dir / filename).write_text(
            json.dumps(schema, indent=2, sort_keys=True) + "\n"
        )


if __name__ == "__main__":
    main()
