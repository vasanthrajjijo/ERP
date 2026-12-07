from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models.sequence import SequenceCounter


def _is_postgres(db: Session) -> bool:
    try:
        bind = db.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"
    except Exception:
        return False


def next_ref(db: Session, model, prefix: str) -> str:
    """Generate sequential references (e.g. SO-000001) backed by an atomic sequences table."""
    pg = _is_postgres(db)
    q = db.query(SequenceCounter).filter(SequenceCounter.prefix == prefix)
    if pg:
        q = q.with_for_update()
    counter = q.first()

    if not counter:
        # Seed initial value from existing rows (e.g. max numeric id) to avoid collisions
        max_id = db.query(func.max(model.id)).scalar() or 0
        try:
            with db.begin_nested():
                counter = SequenceCounter(prefix=prefix, last_value=int(max_id))
                db.add(counter)
                db.flush()
        except IntegrityError:
            pass
        q2 = db.query(SequenceCounter).filter(SequenceCounter.prefix == prefix)
        if pg:
            q2 = q2.with_for_update()
        counter = q2.first()

    counter.last_value += 1
    db.flush()
    return f"{prefix}-{counter.last_value:06d}"
