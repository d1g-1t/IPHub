from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from ip_hub.application.context import Actor, UnitOfWork
from ip_hub.core.security import read_token
from ip_hub.domain.enums import UserRole
from ip_hub.infrastructure.container import Container

_bearer = HTTPBearer(auto_error=False)


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


async def get_session(container: ContainerDep) -> AsyncIterator[AsyncSession]:
    async with container.session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_uow(session: SessionDep, container: ContainerDep) -> UnitOfWork:
    return UnitOfWork(session, container.today)


UowDep = Annotated[UnitOfWork, Depends(get_uow)]


async def get_actor(
    container: ContainerDep, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Actor:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется токен")
    payload = read_token(container.settings.token_secret.get_secret_value(), credentials.credentials)
    return Actor(UUID(payload["sub"]), UUID(payload["org"]), UserRole(payload["role"]))


def require(*roles: UserRole) -> Callable[..., Coroutine[Any, Any, Actor]]:
    async def dependency(actor: Annotated[Actor, Depends(get_actor)]) -> Actor:
        if actor.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав")
        return actor

    return dependency


Reader = Annotated[Actor, Depends(require(*UserRole))]
Writer = Annotated[Actor, Depends(require(UserRole.ADMIN, UserRole.ATTORNEY, UserRole.PARALEGAL))]
Attorney = Annotated[Actor, Depends(require(UserRole.ADMIN, UserRole.ATTORNEY))]
Admin = Annotated[Actor, Depends(require(UserRole.ADMIN))]
