# Machine-readable schemas

These Draft 2020-12 JSON Schemas are generated from strict Pydantic boundary models by
`scripts/generate_schemas.py`. Do not edit generated schema files by hand.

Schemas represent valid record shapes. They do not establish that a record is factually correct,
approved, or executable. Missing or unresolved project information belongs in explicit unresolved
fields. Authorization gates remain separate records and require human evidence outside model
generation.
