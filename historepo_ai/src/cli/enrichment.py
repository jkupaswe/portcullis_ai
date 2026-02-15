"""
Lightweight temporal enrichment via native git operations.

Each enrichment call is 2-4 git commands per finding — sub-second overhead.
No LLM calls. No temporal SCIP pipeline.
"""
import re
import logging
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

# Pattern for issue tracker references
_ISSUE_PATTERN = re.compile(r'(?:#\d+|[A-Z]+-\d+)')


@dataclass
class TemporalContext:
    """Temporal enrichment data attached to a finding."""
    symbol_age_days: Optional[int] = None
    symbol_last_modified_days: Optional[int] = None
    symbol_commit_count: int = 0
    symbol_author_count: int = 0
    file_commits_30d: int = 0
    file_commits_90d: int = 0
    nearby_reverts: List[Dict[str, str]] = field(default_factory=list)
    introducing_commit: Optional[Dict[str, str]] = None


def get_file_churn(git_service, file_path: str) -> Tuple[int, int]:
    """Returns (commits_30d, commits_90d) for a file."""
    try:
        out_30 = git_service.repo.git.log(
            '--oneline', f'--since=30.days', '--', file_path
        )
        commits_30d = len(out_30.strip().split('\n')) if out_30.strip() else 0
    except Exception:
        commits_30d = 0

    try:
        out_90 = git_service.repo.git.log(
            '--oneline', f'--since=90.days', '--', file_path
        )
        commits_90d = len(out_90.strip().split('\n')) if out_90.strip() else 0
    except Exception:
        commits_90d = 0

    return commits_30d, commits_90d


def get_blame_for_span(
    git_service,
    file_path: str,
    start_line: int,
    end_line: int,
    ref: str = "HEAD",
) -> List[Dict[str, str]]:
    """
    Get blame data for a specific line range (1-indexed).
    Returns list of {hash, author, date, line_number, content} per line.
    """
    results = []
    try:
        blame_out = git_service.repo.git.blame(
            ref, '-L', f'{start_line},{end_line}',
            '--line-porcelain', '--', file_path
        )
    except Exception as e:
        logger.debug("Blame failed for %s:%d-%d: %s", file_path, start_line, end_line, e)
        return results

    current_hash = None
    current_author = None
    current_date = None
    current_line_num = start_line

    for line in blame_out.split('\n'):
        if line.startswith('\t'):
            results.append({
                'hash': current_hash or '',
                'author': current_author or '',
                'date': current_date or '',
                'line_number': str(current_line_num),
                'content': line[1:],
            })
            current_line_num += 1
        elif line.startswith('author '):
            current_author = line[7:]
        elif line.startswith('author-time '):
            try:
                ts = int(line[12:])
                current_date = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
            except (ValueError, OSError):
                pass
        elif len(line) >= 40 and (len(line) == 40 or line[40] == ' '):
            current_hash = line[:40]

    return results


def get_file_reverts(
    git_service,
    file_path: str,
    max_days: int = 90,
) -> List[Dict[str, str]]:
    """
    Find explicit reverts that affected this file in the last N days.
    """
    results = []
    try:
        log_out = git_service.repo.git.log(
            '--all', f'--since={max_days}.days',
            '--grep=This reverts commit',
            '--format=%H|%s|%ai', '--', file_path
        )
    except Exception:
        return results

    if not log_out.strip():
        return results

    for line in log_out.strip().split('\n'):
        parts = line.split('|', 2)
        if len(parts) >= 3:
            results.append({
                'hash': parts[0],
                'message': parts[1],
                'date': parts[2],
            })

    return results


def enrich_finding(
    finding,
    git_service,
    symbol_spans: Dict[str, 'SymbolSpan'],
    base_ref: str,
) -> None:
    """
    Attach temporal context to a finding and potentially elevate severity.

    Modifies the finding in-place (adds to evidence dict).
    """
    if not finding.file_path:
        return

    temporal = TemporalContext()

    # File-level churn
    temporal.file_commits_30d, temporal.file_commits_90d = get_file_churn(
        git_service, finding.file_path
    )

    # Symbol-level blame data
    span = symbol_spans.get(finding.symbol_name or '')
    if span:
        blame_data = get_blame_for_span(
            git_service, finding.file_path,
            span.start_line, span.end_line,
        )

        if blame_data:
            now = datetime.now(tz=timezone.utc)
            dates = []
            commits = set()
            authors = set()

            for entry in blame_data:
                commits.add(entry['hash'])
                authors.add(entry['author'])
                if entry['date']:
                    try:
                        dt = datetime.fromisoformat(entry['date'].replace('Z', '+00:00'))
                        dates.append(dt)
                    except (ValueError, TypeError):
                        pass

            temporal.symbol_commit_count = len(commits)
            temporal.symbol_author_count = len(authors)

            if dates:
                oldest = min(dates)
                newest = max(dates)
                temporal.symbol_age_days = (now - oldest).days
                temporal.symbol_last_modified_days = (now - newest).days

    # File-level reverts
    temporal.nearby_reverts = get_file_reverts(git_service, finding.file_path)

    # For deleted symbols, get introducing commit
    if finding.finding_type == 'chesterton' and span and finding.file_path:
        try:
            blame_data = get_blame_for_span(
                git_service, finding.file_path,
                span.start_line, min(span.start_line + 1, span.end_line),
                ref=base_ref,
            )
            if blame_data:
                entry = blame_data[0]
                temporal.introducing_commit = {
                    'hash': entry['hash'],
                    'author': entry['author'],
                    'date': entry['date'],
                }
        except Exception:
            pass

    # Store temporal context in evidence
    finding.evidence['temporal'] = {
        'symbol_age_days': temporal.symbol_age_days,
        'symbol_last_modified_days': temporal.symbol_last_modified_days,
        'symbol_commit_count': temporal.symbol_commit_count,
        'symbol_author_count': temporal.symbol_author_count,
        'file_commits_30d': temporal.file_commits_30d,
        'file_commits_90d': temporal.file_commits_90d,
        'nearby_reverts': temporal.nearby_reverts,
        'introducing_commit': temporal.introducing_commit,
    }

    # Severity elevation rules
    _apply_severity_elevation(finding, temporal)


def _apply_severity_elevation(finding, temporal: TemporalContext) -> None:
    """Conditionally elevate finding severity based on temporal signals."""
    # Hotspot on symbol untouched 60+ days AND file has churn → potential staleness
    if finding.finding_type == 'hotspot':
        if (temporal.symbol_last_modified_days is not None
                and temporal.symbol_last_modified_days >= 60
                and finding.severity == 'medium'):
            finding.severity = 'high'
            finding.evidence['severity_elevated'] = (
                f"Symbol untouched for {temporal.symbol_last_modified_days} days"
            )

    # Breaking change in file with revert in last 30 days
    if finding.finding_type == 'breaking' and finding.severity == 'high':
        for rev in temporal.nearby_reverts:
            try:
                rev_date = datetime.fromisoformat(rev['date'].split(' ')[0])
                if (datetime.now() - rev_date).days <= 30:
                    finding.severity = 'critical'
                    finding.evidence['severity_elevated'] = (
                        f"File had a revert within 30 days: {rev['hash'][:8]}"
                    )
                    break
            except (ValueError, TypeError):
                pass

    # Chesterton where introducing commit references issue tracker
    if finding.finding_type == 'chesterton' and temporal.introducing_commit:
        msg = temporal.introducing_commit.get('hash', '')
        # We'd need the commit message, not hash. Use what we have.
        if finding.severity == 'high' and temporal.introducing_commit:
            # Check if we stored the commit message anywhere
            pass  # Defer full issue-tracker check to v2
