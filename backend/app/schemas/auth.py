from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import UserRole


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    display_name: str | None = None
    role: UserRole = UserRole.MEMBER


class UserUpdate(BaseModel):
    """USR-3c — admin edits to another account. Every field optional; the
    service refuses the two edits that would lock the instance out."""

    display_name: str | None = None
    role: UserRole | None = None
    is_active: bool | None = None


class ProfileUpdate(BaseModel):
    """`PATCH /auth/me` — "Mon compte". A new password needs the current one."""

    display_name: str | None = Field(default=None, max_length=80)
    current_password: str | None = None
    new_password: str | None = Field(default=None, min_length=8)


class UserRead(BaseModel):
    id: UUID
    email: str
    display_name: str | None
    role: UserRole
    base_currency: str
    locale: str
    is_active: bool

