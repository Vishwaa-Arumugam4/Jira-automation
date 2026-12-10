from dataclasses import dataclass, field
from app.constants import FEATURE_CATEGORY
from typing import ClassVar, List


@dataclass
class FeatureStrategy:
    category: ClassVar[List[str]] = FEATURE_CATEGORY
    feature_ids: List[str] = field(default_factory=list)