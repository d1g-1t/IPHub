from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ip_hub.application.context import Actor, UnitOfWork
from ip_hub.core.security import hash_password, verify_password
from ip_hub.domain.enums import UserRole
from ip_hub.domain.errors import AuthError, Conflict, ValidationFailed
from ip_hub.infrastructure.db.models import User

MIN_PASSWORD = 12


async def authenticate(session: AsyncSession, email: str, password: str) -> User:
    user = (await session.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise AuthError("Неверный email или пароль")
    return user


async def create_user(uow: UnitOfWork, actor: Actor, email: str, password: str, role: UserRole) -> User:
    if len(password) < MIN_PASSWORD:
        raise ValidationFailed(f"Пароль короче {MIN_PASSWORD} символов")
    if (await uow.session.execute(select(User.id).where(User.email == email.lower()))).first() is not None:
        raise Conflict("Пользователь с таким email уже есть")
    user = User(org_id=actor.org_id, email=email.lower(), password_hash=hash_password(password), role=role.value)
    uow.session.add(user)
    await uow.session.flush()
    await uow.record(actor, "user.created", user.id, {"role": role.value})
    return user


async def list_users(uow: UnitOfWork, actor: Actor) -> list[User]:
    return await uow.all(select(User).where(User.org_id == actor.org_id).order_by(User.created_at))
