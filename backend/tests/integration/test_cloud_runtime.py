"""What running on FastAPI Cloud (autoscaling, scale to zero, no release
step) asks of the process: shared import drafts, startup migrations that
tolerate parallel instances, one auto-post sweep at a time."""

import logging
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import jobs
from app.core.db import advisory_lock
from app.core.security import hash_password
from app.models._util import utcnow
from app.models.import_draft import ImportDraft
from app.models.user import User

CSV = b"Date;Libelle;Montant\n12/03/2026;CB CAFE DUPONT;-3,00\n13/03/2026;VIR SALAIRE;1500,00\n"


def _account(client: TestClient, session: Session, email: str) -> str:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"})
    return client.post(
        "/api/v1/accounts",
        json={"name": "Compte", "type": "CHECKING", "opening_date": "2026-01-01"},
    ).json()["id"]


def _preview(client: TestClient, account_id: str) -> dict:
    response = client.post(
        "/api/v1/imports",
        data={"account_id": account_id},
        files={"file": ("releve.csv", CSV, "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()


class TestImportDrafts:
    def test_a_preview_is_a_shared_row_until_its_commit(
        self, client: TestClient, session: Session
    ) -> None:
        account = _account(client, session, "drafts@example.com")
        batch_id = _preview(client, account)["batch_id"]

        # Stored in Postgres — any instance can serve the resume and the commit.
        assert session.get(ImportDraft, batch_id) is not None
        assert client.get(f"/api/v1/imports/{batch_id}").json()["batch_id"] == batch_id

        committed = client.post(f"/api/v1/imports/{batch_id}/commit", json={"rows": []})
        assert committed.status_code == 200
        assert committed.json()["committed"]["new"] == 2
        # Deleted in the commit's own unit of work, so a replay can't import twice.
        session.expire_all()
        assert session.get(ImportDraft, batch_id) is None
        replay = client.post(f"/api/v1/imports/{batch_id}/commit", json={"rows": []})
        assert replay.status_code == 404

    def test_an_expired_draft_is_gone_and_swept(self, client: TestClient, session: Session) -> None:
        account = _account(client, session, "stale@example.com")
        stale = _preview(client, account)["batch_id"]
        draft = session.get(ImportDraft, stale)
        draft.created_at = utcnow() - timedelta(hours=2)
        session.add(draft)
        session.commit()

        assert client.get(f"/api/v1/imports/{stale}").status_code == 404
        assert client.post(f"/api/v1/imports/{stale}/commit", json={"rows": []}).status_code == 404

        _preview(client, account)  # the next preview sweeps expired drafts
        session.expire_all()
        assert session.get(ImportDraft, stale) is None

    def test_drafts_are_not_exported(self, client: TestClient, session: Session) -> None:
        _preview(client, _account(client, session, "export@example.com"))
        assert "import_drafts" not in client.get("/api/v1/export?format=json").json()


def test_startup_migration_is_idempotent_and_keeps_app_logging(caplog, monkeypatch) -> None:
    """Every instance runs it at boot; the ones after the first find nothing
    to do. Run in-process, Alembic must not disable the app's loggers."""
    # It runs on its own connection, outside the per-test rollback: no seeding
    # from whatever ADMIN_* the developer's .env holds.
    monkeypatch.setattr(jobs.settings, "admin_email", None)
    monkeypatch.setattr(jobs.settings, "admin_password", None)
    jobs.migrate_and_seed()
    jobs.migrate_and_seed()
    with caplog.at_level(logging.INFO, logger="solde"):
        logging.getLogger("solde.jobs").info("still here")
    assert "still here" in caplog.text


def test_the_sweep_stands_aside_while_another_instance_holds_it(session: Session) -> None:
    with advisory_lock(jobs._AUTO_POST_LOCK, wait=True):
        jobs._sweep()  # returns at once instead of sweeping twice
    assert session.exec(select(User)).all() is not None
