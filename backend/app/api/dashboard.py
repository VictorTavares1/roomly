from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.dashboard import Dashboard
from app.services.dashboard import build_dashboard
from app.services.reservations import expire_pending, now_utc

router = APIRouter(tags=["dashboard"])


# O caminho é o que o frontend já usa.
@router.get("/api/reports/dashboard")
def dashboard(db: DbSession, user: CurrentUser) -> Dashboard:
    expire_pending(db)
    return build_dashboard(db, user, now_utc())
