from solution_architect_ai.application.errors.chat_errors import ChatError


class ArchitectureFailure(ChatError):
    def __init__(self, code: str, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.code: str = code
        self.status_code: int = status_code
