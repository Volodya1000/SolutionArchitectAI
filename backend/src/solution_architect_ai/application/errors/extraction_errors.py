class ExtractionError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code: str = code


class StoredExtractionCorrupt(ExtractionError):
    pass
