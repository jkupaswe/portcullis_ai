"""
Parse raw unified diff text into structured data.

Pure string parsing — no git, no SCIP, no codebase imports.
"""
from dataclasses import dataclass, field
from typing import List, Tuple, Optional
import re


@dataclass
class DiffHunk:
    old_start: int          # Starting line in old file
    old_count: int          # Number of lines in old file
    new_start: int          # Starting line in new file
    new_count: int          # Number of lines in new file
    added_lines: List[Tuple[int, str]] = field(default_factory=list)    # (line_num_in_new_file, content)
    removed_lines: List[Tuple[int, str]] = field(default_factory=list)  # (line_num_in_old_file, content)
    context_lines: List[Tuple[int, str]] = field(default_factory=list)  # (line_num_in_new_file, content)


@dataclass
class FileDiff:
    old_path: Optional[str]    # None for new files
    new_path: Optional[str]    # None for deleted files
    status: str                # "added" | "modified" | "deleted" | "renamed"
    hunks: List[DiffHunk] = field(default_factory=list)

    @property
    def is_deletion(self) -> bool:
        return self.status == "deleted"

    @property
    def is_addition(self) -> bool:
        return self.status == "added"

    @property
    def effective_path(self) -> str:
        """The path that currently exists (new_path for modifications, old_path for deletions)."""
        return self.new_path or self.old_path or ""


_HUNK_HEADER_RE = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')
_DIFF_GIT_RE = re.compile(r'^diff --git a/(.*) b/(.*)')
_RENAME_FROM_RE = re.compile(r'^rename from (.+)')
_RENAME_TO_RE = re.compile(r'^rename to (.+)')


def parse_unified_diff(diff_text: str) -> List[FileDiff]:
    """
    Parse unified diff format into structured FileDiff objects.

    Handles:
    - Standard `diff --git a/path b/path` headers
    - `---` / `+++` path lines (including /dev/null for add/delete)
    - `@@ -old_start,old_count +new_start,new_count @@` hunk headers
    - Lines prefixed with +, -, or space (context)
    - Binary file indicators (skip these)
    - Renamed files (diff --git a/old b/new with rename header)
    """
    if not diff_text or not diff_text.strip():
        return []

    file_diffs: List[FileDiff] = []
    lines = diff_text.split('\n')
    i = 0

    while i < len(lines):
        line = lines[i]

        # Look for diff --git header
        m = _DIFF_GIT_RE.match(line)
        if not m:
            i += 1
            continue

        git_old_path = m.group(1)
        git_new_path = m.group(2)
        i += 1

        # Parse metadata lines until we hit --- or @@
        old_path = git_old_path
        new_path = git_new_path
        rename_from = None
        rename_to = None
        is_binary = False

        while i < len(lines) and not lines[i].startswith('--- ') and not _HUNK_HEADER_RE.match(lines[i]) and not _DIFF_GIT_RE.match(lines[i]):
            meta_line = lines[i]
            if meta_line.startswith('Binary files'):
                is_binary = True
                i += 1
                break
            rm = _RENAME_FROM_RE.match(meta_line)
            if rm:
                rename_from = rm.group(1)
            rm = _RENAME_TO_RE.match(meta_line)
            if rm:
                rename_to = rm.group(1)
            i += 1

        if is_binary:
            continue

        # Parse --- and +++ lines
        minus_path = None
        plus_path = None

        if i < len(lines) and lines[i].startswith('--- '):
            path_str = lines[i][4:]
            if path_str == '/dev/null':
                minus_path = None
            elif path_str.startswith('a/'):
                minus_path = path_str[2:]
            else:
                minus_path = path_str
            i += 1

        if i < len(lines) and lines[i].startswith('+++ '):
            path_str = lines[i][4:]
            if path_str == '/dev/null':
                plus_path = None
            elif path_str.startswith('b/'):
                plus_path = path_str[2:]
            else:
                plus_path = path_str
            i += 1

        # Determine paths
        if rename_from and rename_to:
            old_path = rename_from
            new_path = rename_to
        elif minus_path is not None or plus_path is not None:
            old_path = minus_path
            new_path = plus_path
        # else keep git_old_path / git_new_path

        # Determine status
        if old_path is None and new_path is not None:
            status = "added"
        elif new_path is None and old_path is not None:
            status = "deleted"
        elif rename_from and rename_to:
            status = "renamed"
        elif old_path != new_path:
            status = "renamed"
        else:
            status = "modified"

        file_diff = FileDiff(
            old_path=old_path,
            new_path=new_path,
            status=status,
        )

        # Parse hunks
        while i < len(lines):
            hm = _HUNK_HEADER_RE.match(lines[i])
            if not hm:
                # If we hit another diff header, stop
                if _DIFF_GIT_RE.match(lines[i]):
                    break
                i += 1
                continue

            hunk_old_start = int(hm.group(1))
            hunk_old_count = int(hm.group(2)) if hm.group(2) is not None else 1
            hunk_new_start = int(hm.group(3))
            hunk_new_count = int(hm.group(4)) if hm.group(4) is not None else 1
            i += 1

            hunk = DiffHunk(
                old_start=hunk_old_start,
                old_count=hunk_old_count,
                new_start=hunk_new_start,
                new_count=hunk_new_count,
            )

            old_line = hunk_old_start
            new_line = hunk_new_start

            while i < len(lines):
                hl = lines[i]
                if hl.startswith('@@') or hl.startswith('diff --git') or (not hl and i + 1 < len(lines) and lines[i + 1].startswith('diff --git')):
                    break

                if hl.startswith('-'):
                    content = hl[1:]
                    hunk.removed_lines.append((old_line, content))
                    old_line += 1
                elif hl.startswith('+'):
                    content = hl[1:]
                    hunk.added_lines.append((new_line, content))
                    new_line += 1
                elif hl.startswith(' '):
                    content = hl[1:]
                    hunk.context_lines.append((new_line, content))
                    old_line += 1
                    new_line += 1
                elif hl.startswith('\\'):
                    # "\ No newline at end of file"
                    pass
                else:
                    # Possibly context without leading space (empty lines in some diffs)
                    # Or end of hunk
                    if not hl:
                        # Could be blank context line — check if we're within hunk bounds
                        remaining_old = hunk_old_start + hunk_old_count - old_line
                        remaining_new = hunk_new_start + hunk_new_count - new_line
                        if remaining_old > 0 or remaining_new > 0:
                            hunk.context_lines.append((new_line, ''))
                            old_line += 1
                            new_line += 1
                        else:
                            break
                    else:
                        break

                i += 1

            file_diff.hunks.append(hunk)

        file_diffs.append(file_diff)

    return file_diffs
