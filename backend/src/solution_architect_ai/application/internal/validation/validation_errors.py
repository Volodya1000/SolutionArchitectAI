class EvidenceValidationFailure(ValueError):
    def __init__(self, field_path: str, reason: str) -> None:
        super().__init__(reason)
        self.field_path: str = field_path
        self.reason: str = reason
