from enum import Enum
from dataclasses import dataclass


class Action(str, Enum):
    PASS = "pass"
    NORMALIZE = "normalize"
    WARN = "warn"
    BLOCK = "block"


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str
    evidence: object = None