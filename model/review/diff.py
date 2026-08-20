"""Unified diff parsing and review scoping.

A review tool that comments on unchanged lines is noise: the author did not
write them and cannot act on them in this pull request. Everything here exists
to answer one question — which lines is it legitimate to comment on, and where
does a comment attach on GitHub.

Two coordinate systems matter:

  line      1-indexed line number in the file after the change. This is what
            the analysers report and what GitHub's review API wants alongside
            side="RIGHT".

  position  1-indexed offset within a single file's patch, counting from the
            line immediately after the FIRST @@ header. Every subsequent line
            counts, including context lines, deletions and later @@ headers.
            Required by the older review-comment API and still useful for
            debugging; computed here so callers never have to.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set

# @@ -old_start,old_count +new_start,new_count @@ optional heading
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

# Extensions the analysers understand. Anything else is skipped rather than
# guessed at.
LANG_BY_EXT = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
}


@dataclass
class Hunk:
    old_start: int
    new_start: int
    #: new-file line numbers introduced or modified by this hunk
    added_lines: Set[int] = field(default_factory=set)


@dataclass
class FileDiff:
    """One file's worth of a unified diff."""

    path: str
    old_path: Optional[str] = None
    status: str = "modified"  # added | modified | deleted | renamed
    is_binary: bool = False
    hunks: List[Hunk] = field(default_factory=list)
    #: new-file line number -> position within this file's patch
    position_by_line: Dict[int, int] = field(default_factory=dict)

    @property
    def added_lines(self) -> Set[int]:
        """Every new-file line this diff adds or modifies."""
        out: Set[int] = set()
        for hunk in self.hunks:
            out |= hunk.added_lines
        return out

    @property
    def lang(self) -> Optional[str]:
        for ext, lang in LANG_BY_EXT.items():
            if self.path.endswith(ext):
                return lang
        return None

    @property
    def reviewable(self) -> bool:
        """Whether it is worth analysing this file at all."""
        return (
            not self.is_binary
            and self.status != "deleted"
            and self.lang is not None
            and bool(self.added_lines)
        )

    def position_of(self, line: int) -> Optional[int]:
        return self.position_by_line.get(line)


def _strip_prefix(path: str) -> str:
    """Drop the a/ or b/ that git puts in front of diff paths."""
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path


def parse_diff(text: str) -> List[FileDiff]:
    """Parse a unified diff into per-file records.

    Tolerates the shapes git actually emits: new and deleted files against
    /dev/null, renames, binary markers, "\\ No newline at end of file", and
    files with no hunks at all (a pure mode change, for instance).
    """
    files: List[FileDiff] = []
    current: Optional[FileDiff] = None
    hunk: Optional[Hunk] = None
    new_line = 0
    position = 0
    seen_first_hunk = False

    for raw in text.splitlines():
        if raw.startswith("diff --git "):
            parts = raw.split(" ")
            current = FileDiff(path=_strip_prefix(parts[-1]))
            current.old_path = _strip_prefix(parts[-2]) if len(parts) >= 4 else None
            if current.old_path and current.old_path != current.path:
                current.status = "renamed"
            files.append(current)
            hunk = None
            position = 0
            seen_first_hunk = False
            continue

        if current is None:
            continue

        if raw.startswith("GIT binary patch") or raw.startswith("Binary files "):
            current.is_binary = True
            continue

        if raw.startswith("--- "):
            if raw[4:].strip() == "/dev/null":
                current.status = "added"
            continue

        if raw.startswith("+++ "):
            target = raw[4:].strip()
            if target == "/dev/null":
                current.status = "deleted"
            elif current.status not in ("added", "renamed"):
                current.status = "modified"
            continue

        m = _HUNK.match(raw)
        if m:
            new_line = int(m.group(3))
            hunk = Hunk(old_start=int(m.group(1)), new_start=new_line)
            current.hunks.append(hunk)
            if seen_first_hunk:
                # A later @@ header still occupies a position slot.
                position += 1
            else:
                # Position counting begins on the line AFTER the first header.
                seen_first_hunk = True
                position = 0
            continue

        if not seen_first_hunk or hunk is None:
            # Headers such as "index abc..def 100644" or "similarity index 95%".
            continue

        if raw.startswith("\\"):
            # "\ No newline at end of file" — annotation, not content.
            position += 1
            continue

        position += 1

        if raw.startswith("+"):
            hunk.added_lines.add(new_line)
            current.position_by_line[new_line] = position
            new_line += 1
        elif raw.startswith("-"):
            pass  # consumes a position but no new-file line
        else:
            # Context line (leading space, or an empty line git wrote bare).
            current.position_by_line[new_line] = position
            new_line += 1

    return files


def scope_to_diff(findings: Iterable[dict], file_diff: FileDiff) -> List[dict]:
    """Keep only findings that land on a line this diff introduced.

    Analysis runs over the FULL post-change file, not the diff — the file has
    its imports and its sibling definitions, so the analysers behave as they
    were designed to and the fragment heuristic in the service never engages.
    The narrowing to changed lines happens here, after analysis, so context is
    used for accuracy without widening what gets commented on.
    """
    added = file_diff.added_lines
    scoped = []
    for finding in findings:
        line = finding.get("line")
        if line is None or line not in added:
            continue
        enriched = dict(finding)
        enriched["path"] = file_diff.path
        enriched["position"] = file_diff.position_of(line)
        scoped.append(enriched)
    return scoped


def changed_files(text: str) -> List[FileDiff]:
    """Parse a diff and return only the files worth reviewing."""
    return [f for f in parse_diff(text) if f.reviewable]
