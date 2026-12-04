"""
services.serial_label_service - Printed serial number labels.

Serial = "SN" + 4-digit design code + counter (2 digits for the 6-digit format,
4 digits for the 8-digit format). The design code is derived from the
version's PBOM DOCUMENT_ID and stored with its first printed batch; the
6/8-digit choice is fixed per project by its first batch.
"""
from __future__ import annotations

import zlib

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db.models import BoardDesign, DesignRelease, SerialLabelBatch
from services.design_service import release_document_id

PREFIX = "SN"
MAX_PER_PRINT = 1000


def computed_code(document_id: str) -> str:
    return f"{zlib.crc32(document_id.encode()) % 10000:04d}"


def series(session: Session, release: DesignRelease) -> dict:
    """Design code, fixed digits (or None) and next counter of a version."""
    document_id = release_document_id(release)
    if not document_id:
        raise ValueError("This version has no DOCUMENT_ID with a Vxxx version number")
    used = session.scalar(select(SerialLabelBatch.design_code).where(SerialLabelBatch.release_id == release.id).limit(1))
    collision = False
    if used is None:
        taken = set(session.scalars(select(SerialLabelBatch.design_code).where(SerialLabelBatch.release_id != release.id)))
        used = computed_code(document_id)
        while used in taken:
            collision = True
            used = f"{(int(used) + 1) % 10000:04d}"
    digits = session.scalar(
        select(SerialLabelBatch.digits).join(DesignRelease).join(BoardDesign)
        .where(BoardDesign.project_id == release.board.project_id).limit(1))
    last = session.scalar(select(func.max(SerialLabelBatch.first_number + SerialLabelBatch.count - 1))
                          .where(SerialLabelBatch.release_id == release.id))
    return {"document_id": document_id, "design_code": used, "digits": digits,
            "next_number": (last or 0) + 1, "collision": collision}


def serial(design_code: str, digits: int, number: int) -> str:
    return f"{PREFIX}{design_code}{number:0{digits - 4}d}"


def preview(session: Session, release: DesignRelease, digits: int, count: int) -> list[str]:
    info = series(session, release)
    digits = _digits(info, digits)
    count = _count(info, digits, count)
    return [serial(info["design_code"], digits, n) for n in range(info["next_number"], info["next_number"] + count)]


def create_batch(session: Session, release_id: int, digits: int, count: int) -> SerialLabelBatch:
    release = session.get(DesignRelease, release_id)
    if not release:
        raise ValueError("Choose a design version")
    info = series(session, release)
    digits = _digits(info, digits)
    batch = SerialLabelBatch(release_id=release.id, design_code=info["design_code"], digits=digits,
                             first_number=info["next_number"], count=_count(info, digits, count))
    session.add(batch)
    session.flush()
    return batch


def batch_serials(batch: SerialLabelBatch) -> list[str]:
    return [serial(batch.design_code, batch.digits, n)
            for n in range(batch.first_number, batch.first_number + batch.count)]


def _digits(info: dict, digits) -> int:
    try:
        digits = int(digits)
    except (TypeError, ValueError):
        digits = 0
    if info["digits"]:
        return info["digits"]
    if digits not in (6, 8):
        raise ValueError("Choose 6 or 8 digits")
    return digits


def _count(info: dict, digits: int, count) -> int:
    try:
        count = int(count)
    except (TypeError, ValueError):
        raise ValueError("Count must be a whole number") from None
    if not 1 <= count <= MAX_PER_PRINT:
        raise ValueError(f"Print 1 to {MAX_PER_PRINT} labels at once")
    left = 10 ** (digits - 4) - info["next_number"]
    if count > left:
        raise ValueError(f"Only {max(left, 0)} serial numbers are left for this version in the {digits}-digit format")
    return count
