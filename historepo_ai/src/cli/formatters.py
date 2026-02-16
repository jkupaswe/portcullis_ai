"""
Finding and GateReport dataclasses, plus JSON and text output formatters.
"""
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from datetime import datetime
import json


@dataclass
class Finding:
    finding_type: str       # "circular_dependency" | "hotspot" | "revert" | "chesterton" | "breaking" | "boundary_violation" | "drift"
    severity: str           # "critical" | "high" | "medium" | "low" | "info"
    title: str              # One-line summary
    description: str        # Multi-line explanation with evidence
    file_path: Optional[str] = None
    line_number: Optional[int] = None
    symbol_name: Optional[str] = None
    symbol_id: Optional[str] = None
    evidence: Dict[str, Any] = field(default_factory=dict)
    suppressed: bool = False
    suppression_reason: Optional[str] = None


@dataclass
class GateReport:
    findings: List[Finding]             # Active (non-suppressed) findings only
    suppressed_findings: List[Finding]  # Findings matched by portcullis:ignore
    drift: Dict[str, Any]
    metadata: Dict[str, Any]            # repo_path, base_ref, head_ref, timestamp, resolution_coverage

    @property
    def all_findings(self) -> List[Finding]:
        return self.findings + self.suppressed_findings

    @property
    def max_severity(self) -> str:
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
        if not self.findings:
            return "info"
        return min(self.findings, key=lambda f: severity_order.get(f.severity, 99)).severity

    def should_fail(self, fail_on: str) -> bool:
        """Check if any ACTIVE finding meets or exceeds the fail_on severity."""
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
        threshold = severity_order.get(fail_on, 4)
        return any(severity_order.get(f.severity, 4) <= threshold for f in self.findings)


def _finding_to_dict(f: Finding) -> Dict[str, Any]:
    d = {
        "finding_type": f.finding_type,
        "severity": f.severity,
        "title": f.title,
        "description": f.description,
    }
    if f.file_path is not None:
        d["file_path"] = f.file_path
    if f.line_number is not None:
        d["line_number"] = f.line_number
    if f.symbol_name:
        d["symbol_name"] = f.symbol_name
    if f.symbol_id:
        d["symbol_id"] = f.symbol_id
    if f.evidence:
        d["evidence"] = f.evidence
    # Promote stability to top-level for JSON convenience
    if f.evidence.get("stability"):
        d["stability"] = f.evidence["stability"]
    if f.evidence.get("severity_escalation"):
        d["severity_escalation"] = f.evidence["severity_escalation"]
    if f.suppressed:
        d["suppressed"] = True
        d["suppression_reason"] = f.suppression_reason
    return d


def format_json(report: GateReport) -> str:
    """Machine-readable JSON output for CI integration."""
    severity_counts: Dict[str, int] = {}
    for f in report.findings:
        severity_counts[f.severity] = severity_counts.get(f.severity, 0) + 1

    output = {
        "findings": [_finding_to_dict(f) for f in report.findings],
        "suppressed": [_finding_to_dict(f) for f in report.suppressed_findings],
        "drift": report.drift,
        "metadata": report.metadata,
        "summary": {
            "total": len(report.all_findings),
            "active": len(report.findings),
            "suppressed": len(report.suppressed_findings),
            "max_severity": report.max_severity,
            "severity_counts": severity_counts,
        },
    }
    return json.dumps(output, indent=2, default=str)


_SEVERITY_LABEL = {
    "critical": "CRITICAL",
    "high": "HIGH",
    "medium": "MEDIUM",
    "low": "LOW",
    "info": "INFO",
}

_TYPE_LABEL = {
    "circular_dependency": "CIRCULAR DEPENDENCY",
    "hotspot": "HOTSPOT MODIFICATION",
    "revert": "REVERTED PATTERN",
    "chesterton": "CHESTERTON'S FENCE",
    "breaking": "BREAKING CHANGE",
    "boundary_violation": "BOUNDARY VIOLATION",
    "drift": "DRIFT METRIC",
}


def _format_greenfield_finding(f: Finding) -> str:
    """Compact rendering for collapsed greenfield boundary findings."""
    lines: List[str] = []
    lines.append("NEW PACKAGE DEPENDENCIES -- INFO")

    pkg = f.evidence.get("source_package", "?")
    total = f.evidence.get("total_imports", 0)
    target_packages = f.evidence.get("target_packages", {})

    lines.append(f"  New package `{pkg}` established {total} cross-package dependencies")

    # Sort targets by count descending, cap at 5
    sorted_targets = sorted(target_packages.items(), key=lambda x: -x[1])
    top_5 = sorted_targets[:5]
    remainder = len(sorted_targets) - 5

    target_parts = [f"{t} ({c})" for t, c in top_5]
    target_line = ", ".join(target_parts)
    if remainder > 0:
        target_line += f", and {remainder} others"

    lines.append(f"  Targets: {target_line}")

    return '\n'.join(lines)


def _format_one_finding(f: Finding, suppressed: bool = False) -> str:
    # Special rendering for collapsed greenfield summaries
    if f.evidence.get("greenfield_collapse") and not suppressed:
        return _format_greenfield_finding(f)

    type_label = _TYPE_LABEL.get(f.finding_type, f.finding_type.upper())
    sev_label = _SEVERITY_LABEL.get(f.severity, f.severity.upper())
    lines: List[str] = []

    header = f"{type_label} -- {sev_label}"
    # Show severity escalation reason
    escalation = f.evidence.get("severity_escalation")
    if escalation and not suppressed:
        header += f" ({escalation})"
    if suppressed:
        header += "  [SUPPRESSED]"
    lines.append(header)

    if f.file_path:
        loc = f"  {f.file_path}"
        if f.symbol_name:
            loc += f" -> {f.symbol_name}"
        lines.append(loc)

    if suppressed and f.suppression_reason:
        lines.append(f"  Suppressed: {f.suppression_reason}")
    else:
        # Render description lines, injecting Stability after "Blast radius"
        # or "callers" line for hotspot/breaking findings.
        stability_line = f.evidence.get("stability_line") if not suppressed else None
        stability_inserted = False
        desc_lines = f.description.strip().split('\n')

        for desc_line in desc_lines:
            lines.append(f"  {desc_line}")
            # Insert stability after the "Blast radius" line (hotspots)
            # or after the caller count line (breaking changes)
            if stability_line and not stability_inserted:
                if (desc_line.startswith("Blast radius:")
                        or (f.finding_type == "breaking"
                            and "callers." in desc_line)):
                    lines.append(f"  {stability_line}")
                    stability_inserted = True

        # If stability wasn't inserted mid-description (e.g. format mismatch),
        # append it at the end before dependents.
        if stability_line and not stability_inserted:
            lines.append(f"  {stability_line}")

    return '\n'.join(lines)


def format_text(report: GateReport) -> str:
    """Human-readable terminal output."""
    parts: List[str] = []
    separator = '\u2501' * 50  # ━

    parts.append(separator)

    # Active findings first
    for f in report.findings:
        parts.append(_format_one_finding(f))
        parts.append('')

    # Suppressed findings after (collapsed)
    for f in report.suppressed_findings:
        parts.append(_format_one_finding(f, suppressed=True))
        parts.append('')

    # Drift section
    if report.drift:
        parts.append("DRIFT METRIC -- INFO")
        d = report.drift
        parts.append(f"  Symbols modified: {d.get('symbols_modified', 0)}, "
                      f"added: {d.get('symbols_added', 0)}, "
                      f"deleted: {d.get('symbols_deleted', 0)}")
        parts.append(f"  Cross-file edges touched: {d.get('cross_file_edges_touched', 0)}")
        pkgs = d.get('packages_affected', [])
        if pkgs:
            parts.append(f"  Packages affected: {', '.join(pkgs)}")
        parts.append('')

    parts.append(separator)

    # Summary line
    active_count = len(report.findings)
    suppressed_count = len(report.suppressed_findings)

    sev_counts: Dict[str, int] = {}
    for f in report.findings:
        sev_counts[f.severity] = sev_counts.get(f.severity, 0) + 1

    sev_parts = []
    for s in ("critical", "high", "medium", "low", "info"):
        c = sev_counts.get(s, 0)
        if c > 0:
            sev_parts.append(f"{c} {s}")

    if active_count > 0:
        summary = f"{active_count} finding{'s' if active_count != 1 else ''}"
        if sev_parts:
            summary += f" ({', '.join(sev_parts)})"
    else:
        summary = "0 active findings"

    if suppressed_count > 0:
        summary += f", {suppressed_count} suppressed"

    parts.append(summary)

    # Resolution stats
    meta = report.metadata
    res = meta.get("resolution_stats", {})
    total = res.get("lines_total", 0)
    resolved = res.get("lines_resolved", 0)
    if total > 0:
        pct = 100.0 * resolved / total
        parts.append(f"Resolution: {resolved}/{total} lines mapped ({pct:.1f}%)")

    return '\n'.join(parts)
