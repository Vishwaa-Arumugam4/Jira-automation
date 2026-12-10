from abc import ABC, abstractmethod
from dataclasses import dataclass

@dataclass
class BaseBranchStrategy(ABC):

    @abstractmethod
    def process_branch_ids(self) -> None:
        pass