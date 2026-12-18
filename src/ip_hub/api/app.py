from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ip_hub.api.routers import calculators, cases, docket, licenses, patents, system, trademarks, watch
from ip_hub.core.config import Settings, get_settings
from ip_hub.core.logging import configure_logging
from ip_hub.domain.errors import DomainError
from ip_hub.infrastructure.container import Container, build_container

API_PREFIX = "/api/v1"


async def domain_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, DomainError):
        raise exc
    return JSONResponse(
        status_code=exc.http_status, content={"code": exc.code, "message": exc.message, "basis": exc.basis}
    )


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    resolved = settings or (container.settings if container else get_settings())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        if not hasattr(app.state, "container"):
            app.state.container = build_container(resolved)
        yield
        await app.state.container.close()

    app = FastAPI(
        title="IP Hub",
        version="0.2.0",
        lifespan=lifespan,
        docs_url="/docs" if resolved.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if resolved.docs_enabled else None,
    )
    if container is not None:
        app.state.container = container
    app.add_exception_handler(DomainError, domain_error_handler)
    for module in (system, calculators, trademarks, patents, licenses, docket, watch, cases):
        app.include_router(module.router, prefix=API_PREFIX)
    return app
