from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.orm.exc import StaleDataError

from app.metrics import VERSION_CONFLICTS

VERSION_CONFLICT_DETAIL = "The record was changed by someone else. Reload it and try again."
DATABASE_UNAVAILABLE_DETAIL = "The budget database is unavailable. Try again in a moment."


class UnauthorizedError(Exception):
    """No valid token (answered with 401)."""

    def __init__(self, detail: str):
        self.detail = detail


class ForbiddenError(Exception):
    """A valid token, but not enough to use this service (answered with 403)."""

    def __init__(self, detail: str):
        self.detail = detail


class NotFoundError(Exception):
    def __init__(self, entity: str):
        self.entity = entity


class VersionConflictError(Exception):
    def __init__(self, current_version: int | None = None):
        self.current_version = current_version


class ConflictError(Exception):
    """A business conflict other than a stale version, e.g. a duplicate name."""

    def __init__(self, detail: str):
        self.detail = detail


class BusinessRuleError(Exception):
    """Request data is well-formed but breaks a rule (answered with 422)."""

    def __init__(self, detail: str):
        self.detail = detail


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(UnauthorizedError)
    async def unauthorized(_: Request, exc: UnauthorizedError):
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": exc.detail},
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(ForbiddenError)
    async def forbidden(_: Request, exc: ForbiddenError):
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": exc.detail})

    @app.exception_handler(NotFoundError)
    async def not_found(_: Request, exc: NotFoundError):
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": f"{exc.entity} not found"},
        )

    @app.exception_handler(VersionConflictError)
    async def version_conflict(_: Request, exc: VersionConflictError):
        VERSION_CONFLICTS.inc()
        content = {"detail": VERSION_CONFLICT_DETAIL}
        if exc.current_version is not None:
            content["current_version"] = exc.current_version
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=content)

    # Two requests passed the version check at the same moment: the database
    # UPDATE ... WHERE version = <old> matched no row for the second one.
    @app.exception_handler(StaleDataError)
    async def stale_data(_: Request, __: StaleDataError):
        VERSION_CONFLICTS.inc()
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": VERSION_CONFLICT_DETAIL},
        )

    @app.exception_handler(ConflictError)
    async def conflict(_: Request, exc: ConflictError):
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": exc.detail})

    @app.exception_handler(BusinessRuleError)
    async def business_rule(_: Request, exc: BusinessRuleError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": exc.detail},
        )

    # The database is unreachable (down, restarting, connection lost). A clean 503 with
    # JSON, like /health, instead of a plain-text 500: clients can tell it's temporary.
    @app.exception_handler(OperationalError)
    @app.exception_handler(InterfaceError)
    async def database_unavailable(_: Request, __: Exception):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": DATABASE_UNAVAILABLE_DETAIL},
            headers={"Retry-After": "5"},
        )
