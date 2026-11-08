from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class AttachmentRead(BaseModel):
    id: UUID
    transaction_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: datetime
