"""What the generator remembers between restarts: which customers exist."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class State:
    customers: list[str] = field(default_factory=list)
    next_number: int = 1


class StateFile:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> State:
        if not self.path.exists():
            return State()
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return State(customers=list(raw["customers"]), next_number=int(raw["next_number"]))

    def save(self, state: State) -> None:
        """Write to a temp file and rename, so a crash never leaves half a file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"customers": state.customers, "next_number": state.next_number}),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)
