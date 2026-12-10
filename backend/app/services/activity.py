from sqlalchemy.orm import Session

from app.models.activity_log import ActivityLog


def log_activity(db: Session, user_id: int, action_type: str, description: str) -> None:
    """Junta o registo à transação atual: grava-se com a ação, ou não se grava nada."""
    db.add(ActivityLog(user_id=user_id, action_type=action_type, description=description[:255]))
