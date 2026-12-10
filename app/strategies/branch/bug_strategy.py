from dataclasses import dataclass, field
from app.constants import BUG_CATEGORY
from typing import ClassVar, List

@dataclass
class BugStrategy:
    category: ClassVar[List[str]] = BUG_CATEGORY
    bug_ids: List[str] = field(default_factory=list)
