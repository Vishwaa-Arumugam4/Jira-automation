from dataclasses import dataclass, field
from app.constants import EPIC_CATEGORY
from typing import ClassVar, List


@dataclass
class EpicStrategy:
    category: ClassVar[List[str]] = EPIC_CATEGORY
    epic_ids: List[str] = field(default_factory=list)