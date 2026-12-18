from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

class NotFoundError(Exception):
    def __init__(self, entity: str):
        self.entity = entity


class UnauthorizedError(Exception):
    def __init__(self, detail: str):
        self.detail = detail


class ForbiddenError(Exception):
    def __init__(self, detail: str):
        self.detail = detail


class ConflictError(Exception):
    """A business conflict e.g. the email is already registered."""

    def __init__(self, detail: str):
        self.detail = detail


class BusinessRuleError(Exception):
    """Request data is well-formed but breaks a rule (answered with 422)."""

    def __init__(self, detail: str):
        self.detail = detail


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(NotFoundError)
    async def not_found(_: Request, exc: NotFoundError):
        return JSONResponse(status_code=404, content={"detail": f"{exc.entity} not found"})

    @app.exception_handler(ForbiddenError)
    async def forbidden(_: Request, exc: ForbiddenError):
        return JSONResponse(status_code=403, content={"detail": exc.detail})

    @app.exception_handler(UnauthorizedError)
    async def unauthorized(_: Request, exc: UnauthorizedError):
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": exc.detail},
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(ConflictError)
    async def conflict(_: Request, exc: ConflictError):
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": exc.detail})

    @app.exception_handler(BusinessRuleError)
    async def business_rule(_: Request, exc: BusinessRuleError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, content={"detail": exc.detail}
        )
