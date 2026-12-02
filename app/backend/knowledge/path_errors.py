"""Stable, redacted business errors for learning paths."""


class PathError(ValueError):
    def __init__(self, code, status=422):
        self.code, self.status = code, status
        super().__init__(code)


def require_path(condition, code, status=422):
    if not condition:
        raise PathError(code, status)
