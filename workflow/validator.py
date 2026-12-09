"""Validators for handoff packets, evidence matrix, manifest, and gates.

Implements plan sections 6, 7, and 9. External pattern sources are cited in
README.md (E1-E5); this module makes no performance claims.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path

ROLES = {"ORCH", "INTAKE", "RESEARCH", "VERIFY", "ARCH", "DEV", "QA"}
HANDOFF_TARGETS = ROLES | {"USER"}
STAGES = {"S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"}
GATES = {"G0", "G1", "G3", "G4", "G5", "G6"}
VERIFIER_STATUSES = {"VERIFIED", "UNVERIFIED", "REFUTED"}
EVIDENCE_COLUMNS = [
    "claim_id", "claim", "research_question_id", "source_title",
    "source_url_or_path", "locator", "source_type", "supports_or_refutes",
    "verifier_status", "notes",
]
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _err(code: str, detail: str) -> str:
    return f"{code}: {detail}"


def validate_handoff(packet: dict, run_dir: Path | None = None) -> list[str]:
    """Validate a handoff packet against plan section 6. Returns reason codes."""
    errors: list[str] = []
    if not isinstance(packet, dict):
        return [_err("E_PACKET_TYPE", "handoff packet must be a JSON object")]
    required = [
        "handoff_id", "task_id", "run_id", "from_role", "to_role",
        "stage_from", "stage_to", "attempt", "inputs",
        "acceptance_criteria_ref", "expected_output", "next_action",
        "max_attempts", "status",
    ]
    for field in required:
        if field not in packet or packet[field] in ("", None):
            errors.append(_err("E_PACKET_FIELD", f"missing or empty field: {field}"))
    if errors:
        return errors

    if packet["from_role"] not in ROLES:
        errors.append(_err("E_PACKET_ROLE", f"unknown from_role: {packet['from_role']}"))
    if packet["to_role"] not in HANDOFF_TARGETS:
        errors.append(_err("E_PACKET_ROLE", f"unknown to_role: {packet['to_role']}"))
    for field in ("stage_from", "stage_to"):
        if packet[field] not in STAGES:
            errors.append(_err("E_PACKET_STAGE", f"{field} must be one of S0-S7"))
    if packet.get("gate_required") not in GATES | {None}:
        errors.append(_err("E_PACKET_GATE", "gate_required must be G0/G1/G3/G4/G5/G6 or null"))
    attempt, max_attempts = packet["attempt"], packet["max_attempts"]
    if not isinstance(attempt, int) or attempt < 1:
        errors.append(_err("E_PACKET_ATTEMPT", "attempt must be an integer >= 1"))
    if not isinstance(max_attempts, int) or max_attempts < 1:
        errors.append(_err("E_PACKET_ATTEMPT", "max_attempts must be an integer >= 1"))
    elif isinstance(attempt, int) and attempt > max_attempts:
        errors.append(_err("E_PACKET_ATTEMPT", "attempt exceeds max_attempts (bounded loop, pattern E5)"))
    if packet["status"] not in {"PROPOSED", "ACCEPTED", "REJECTED", "BLOCKED"}:
        errors.append(_err("E_PACKET_STATUS", f"unknown status: {packet['status']}"))

    if not isinstance(packet["inputs"], list):
        errors.append(_err("E_PACKET_INPUTS", "inputs must be an array"))
    elif run_dir is not None:
        run_dir = Path(run_dir)
        for item in packet["inputs"]:
            rel = item.get("path", "") if isinstance(item, dict) else ""
            digest = item.get("sha256", "") if isinstance(item, dict) else ""
            target = run_dir / rel
            if not rel or not target.is_file():
                errors.append(_err("E_INPUT_MISSING", f"input artifact not found: {rel}"))
            elif not _SHA256_RE.match(str(digest)):
                errors.append(_err("E_INPUT_HASH", f"malformed sha256 for {rel}"))
            elif sha256_of(target) != digest:
                errors.append(_err("E_INPUT_HASH", f"sha256 mismatch for {rel}"))
        ref = packet["acceptance_criteria_ref"]
        if not (run_dir / ref).is_file():
            errors.append(_err("E_INPUT_MISSING", f"acceptance criteria not found: {ref}"))
    return errors


def read_evidence_matrix(path: Path) -> tuple[list[str], list[dict]]:
    errors: list[str] = []
    path = Path(path)
    if not path.is_file():
        return [_err("E_EVIDENCE_MISSING", f"evidence matrix not found: {path}")], []
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != EVIDENCE_COLUMNS:
            errors.append(_err(
                "E_EVIDENCE_HEADER",
                f"expected columns {EVIDENCE_COLUMNS}, got {reader.fieldnames}",
            ))
            return errors, []
        rows = list(reader)
    seen: set[str] = set()
    for i, row in enumerate(rows, start=2):
        claim_id = (row.get("claim_id") or "").strip()
        if not claim_id:
            errors.append(_err("E_EVIDENCE_ROW", f"line {i}: empty claim_id"))
            continue
        if claim_id in seen:
            errors.append(_err("E_EVIDENCE_ROW", f"line {i}: duplicate claim_id {claim_id}"))
        seen.add(claim_id)
        status = (row.get("verifier_status") or "").strip()
        if status not in VERIFIER_STATUSES:
            errors.append(_err("E_EVIDENCE_STATUS", f"{claim_id}: verifier_status must be one of {sorted(VERIFIER_STATUSES)}"))
        if status == "VERIFIED":
            if not (row.get("source_url_or_path") or "").strip():
                errors.append(_err("E_EVIDENCE_SOURCE", f"{claim_id}: VERIFIED row lacks source_url_or_path"))
            if not (row.get("locator") or "").strip():
                errors.append(_err("E_EVIDENCE_LOCATOR", f"{claim_id}: VERIFIED row lacks locator"))
    return errors, rows


def validate_evidence_matrix(path: Path) -> list[str]:
    errors, _rows = read_evidence_matrix(path)
    return errors


def check_join_barrier(rq_ids: list[str], matrix_path: Path) -> list[str]:
    """Plan section 8: every RQ needs a row or an explicit NO_SOURCE_FOUND sentinel."""
    errors, rows = read_evidence_matrix(matrix_path)
    if errors:
        return errors
    covered = {(r.get("research_question_id") or "").strip() for r in rows}
    sentinels = {(r.get("claim_id") or "").strip() for r in rows}
    out: list[str] = []
    for rq in rq_ids:
        if rq not in covered and f"{rq}-NOSOURCE" not in sentinels:
            out.append(_err("E_JOIN_BARRIER", f"{rq}: no evidence row and no {rq}-NOSOURCE sentinel"))
    return out


def find_conflicts(matrix_path: Path) -> list[str]:
    """Return notes for identical claim text asserted as both supports and refutes."""
    _errors, rows = read_evidence_matrix(matrix_path)
    by_claim: dict[str, set[str]] = {}
    for row in rows:
        key = re.sub(r"\s+", " ", (row.get("claim") or "").strip().lower())
        stance = (row.get("supports_or_refutes") or "").strip().lower()
        if key and stance:
            by_claim.setdefault(key, set()).add(stance)
    return [
        f"CONFLICT: claim asserted with stances {sorted(stances)}: {claim[:80]}"
        for claim, stances in by_claim.items()
        if {"supports", "refutes"} <= stances
    ]


def check_synthesis_traceability(synthesis_path: Path, matrix_path: Path) -> list[str]:
    """Plan G3/V9: claim IDs cited in synthesis must exist and be VERIFIED."""
    errors, rows = read_evidence_matrix(matrix_path)
    if errors:
        return errors
    status_by_id = {(r.get("claim_id") or "").strip(): (r.get("verifier_status") or "").strip() for r in rows}
    text = Path(synthesis_path).read_text(encoding="utf-8")
    cited = sorted(set(re.findall(r"\bC\d+[A-Z]?\b", text)))
    out: list[str] = []
    for cid in cited:
        if cid not in status_by_id:
            out.append(_err("E_SYNTHESIS_CLAIM", f"synthesis cites unknown claim {cid}"))
        elif status_by_id[cid] != "VERIFIED":
            out.append(_err(
                "E_SYNTHESIS_CLAIM",
                f"synthesis cites {cid} with status {status_by_id[cid]}; load-bearing claims must be VERIFIED",
            ))
    return out


def check_intake_complete(run_dir: Path) -> list[str]:
    """Plan G0: objective, definition of done, constraints, criteria present."""
    run_dir = Path(run_dir)
    errors: list[str] = []
    brief = run_dir / "00-intake" / "task-brief.md"
    if not brief.is_file():
        return [_err("E_INTAKE_MISSING", "00-intake/task-brief.md not found")]
    text = brief.read_text(encoding="utf-8")

    def section_nonempty(heading: str) -> bool:
        m = re.search(rf"^##\s+{re.escape(heading)}\s*$([\s\S]*?)(?=^##\s+|\Z)", text, re.M)
        return bool(m and m.group(1).strip())

    for heading in ("Objective", "Constraints", "Definition of done", "Inputs available (paths/URLs)"):
        if not section_nonempty(heading):
            errors.append(_err("E_INTAKE_SECTION", f"task-brief section empty or missing: {heading}"))
    criteria = run_dir / "00-intake" / "acceptance-criteria.yaml"
    if not criteria.is_file():
        errors.append(_err("E_INTAKE_MISSING", "acceptance-criteria.yaml not found"))
    else:
        ctext = criteria.read_text(encoding="utf-8")
        if not re.search(r"statement:\s*\S+", ctext):
            errors.append(_err("E_INTAKE_CRITERIA", "acceptance-criteria.yaml has no non-empty statement"))
    return errors


def load_manifest(run_dir: Path) -> dict:
    path = Path(run_dir) / "run-manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


def validate_run_dir(run_dir: Path) -> list[str]:
    """Manifest artifact hashes + audit-log parseability (plan section 7)."""
    run_dir = Path(run_dir)
    errors: list[str] = []
    manifest_path = run_dir / "run-manifest.json"
    if not manifest_path.is_file():
        return [_err("E_MANIFEST_MISSING", "run-manifest.json not found")]
    try:
        manifest = load_manifest(run_dir)
    except (json.JSONDecodeError, OSError) as exc:
        return [_err("E_MANIFEST_PARSE", str(exc))]
    for field in ("task_id", "run_id", "state", "artifacts", "gates", "handoffs", "counters"):
        if field not in manifest:
            errors.append(_err("E_MANIFEST_FIELD", f"missing manifest field: {field}"))
    for art in manifest.get("artifacts", []):
        target = run_dir / art.get("path", "")
        if not target.is_file():
            errors.append(_err("E_ARTIFACT_MISSING", f"registered artifact missing: {art.get('path')}"))
        elif sha256_of(target) != art.get("sha256"):
            errors.append(_err("E_ARTIFACT_HASH", f"artifact hash mismatch: {art.get('path')}"))
    audit = run_dir / "audit-log.jsonl"
    if audit.is_file():
        for i, line in enumerate(audit.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                json.loads(line)
            except json.JSONDecodeError:
                errors.append(_err("E_AUDIT_PARSE", f"audit-log.jsonl line {i} is not valid JSON"))
    return errors


def gate_allows_external(manifest: dict, gate_id: str) -> bool:
    """True only if a passing gate record for gate_id exists (plan sections 4/9)."""
    return any(
        g.get("gate_id") == gate_id and g.get("passed") is True
        for g in manifest.get("gates", [])
    )
