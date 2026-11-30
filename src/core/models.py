"""Plain data shared by the analysis and the export."""
from dataclasses import dataclass
from pathlib import Path


@dataclass
class PoemOccurrence:
    """One poem block found in a source TXT file."""

    path: Path
    heading: str
    text: str
    block_number: int
    language: str = "Other"
