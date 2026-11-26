from fastapi import HTTPException


class AppError(HTTPException):
    """Error with a stable machine-readable code: {"detail": {"code": ..., "message": ...}}."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(status_code=status_code, detail={"code": code, "message": message})


def not_found(what: str = "Resource") -> AppError:
    # Also used for private resources the caller may not see: do not leak their existence.
    return AppError(404, "not_found", f"{what} not found")


def forbidden(message: str = "You are not allowed to do this") -> AppError:
    return AppError(403, "forbidden", message)


def conflict(code: str, message: str) -> AppError:
    return AppError(409, code, message)
