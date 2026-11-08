"""First-run bootstrap: creates the initial admin user from
`ADMIN_EMAIL`/`ADMIN_PASSWORD` if the `users` table is empty. There is no
public self-registration (USR-3: an admin creates/invites everyone else)."""

from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.users import UserRepository
from app.services.categories import seed_default_categories


def seed_admin_user(session: Session) -> User | None:
    users = UserRepository(session)
    if users.count() > 0:
        return None

    if not settings.admin_email or not settings.admin_password:
        raise RuntimeError(
            "Users table is empty but ADMIN_EMAIL/ADMIN_PASSWORD are not set — "
            "cannot seed the first admin."
        )

    admin = User(
        email=settings.admin_email,
        password_hash=hash_password(settings.admin_password),
        display_name="Admin",
        role=UserRole.ADMIN,
    )
    users.add(admin)
    session.flush()  # need admin.id to seed categories, before the one commit below
    seed_default_categories(session, admin)
    session.commit()
    session.refresh(admin)
    return admin


def main() -> None:
    with Session(engine) as session:
        admin = seed_admin_user(session)
        if admin is not None:
            print(f"Seeded admin user: {admin.email}")
        else:
            print("Users table already populated — nothing to seed.")


if __name__ == "__main__":
    main()
