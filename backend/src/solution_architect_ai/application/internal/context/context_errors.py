from solution_architect_ai.application.errors.extraction_errors import ExtractionError


class ContextTooLarge(ExtractionError):
    def __init__(self, detail: str) -> None:
        super().__init__("context_too_large")
        self.detail: str = detail
