from sqlalchemy.orm import Session

from ..models import RM_COLUMN_TO_ATTR, ChangeRecord, Requirement


def record_change(
    db: Session,
    req: Requirement,
    field: str,
    old_value: str,
    new_value: str,
    source: str,
    note: str = "",
):
    db.add(
        ChangeRecord(
            project_id=req.project_id,
            requirement_id=req.id,
            req_key=req.req_key,
            field=field,
            old_value=old_value or "",
            new_value=new_value or "",
            source=source,
            note=note,
        )
    )


def write_fields(db: Session, req: Requirement, values: dict, source: str, note: str = "") -> list:
    """Set ``values`` (RM column -> new value) on ``req``, one change record per
    field that differs; the (column, old, new) of each field written."""
    written = []
    for column, new_value in values.items():
        attr = RM_COLUMN_TO_ATTR[column]
        old_value = getattr(req, attr) or ""
        if new_value != old_value:
            record_change(db, req, column, old_value, new_value, source=source, note=note)
            setattr(req, attr, new_value)
            written.append((column, old_value, new_value))
    return written


def record_rejection(db: Session, req: Requirement, field: str, kept: str, rejected: str):
    """The user kept ``kept`` over the file's value ``rejected``: a ``review``
    record, old and new both the kept value. The note holds the rejected value
    exactly, so the next import keeps the field silently while the file says
    the same and asks again when it says something else."""
    record_change(db, req, field, kept, kept, source="review", note=rejected)
