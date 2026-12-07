from enum import StrEnum


class ChatTitleState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    MANUAL = "manual"

    @property
    def terminal(self) -> bool:
        return self not in {self.PENDING, self.RUNNING}
