from polyfactory.factories.pydantic_factory import ModelFactory

from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User


class UserFactory(ModelFactory[User]):
    __model__ = User
    __allow_none_optionals__ = 0.0

    role = UserRole.MEMBER

    @classmethod
    def password_hash(cls) -> str:
        return hash_password("factory-default-password")
