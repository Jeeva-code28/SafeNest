from __future__ import annotations

import json
import logging

from sqlalchemy.orm import Session

from app.core.config import get_settings, resolve_age_group
from app.core.security import hash_password
from app.models import Baseline, Child, Contact, User, Zone
from app.ml.baseline import default_baseline_for

logger = logging.getLogger(__name__)


def ensure_default_baselines(db: Session, child: Child) -> None:
    """Seed age-group default baselines for a new child across activities & time buckets."""
    existing = db.query(Baseline).filter(Baseline.child_id == child.id).count()
    if existing > 0:
        return
    activities = ("sleeping", "resting", "studying", "walking", "playing", "running")
    buckets = ("night", "morning", "afternoon", "evening")
    rep_hour = {"night": 2, "morning": 9, "afternoon": 15, "evening": 20}
    rows = []
    for act in activities:
        for bucket in buckets:
            st = default_baseline_for(child.age, act, rep_hour[bucket])
            rows.append(
                Baseline(
                    child_id=child.id,
                    activity=act,
                    time_bucket=bucket,
                    hr_median=st.hr_median,
                    hr_mad=st.hr_mad,
                    spo2_median=st.spo2_median,
                    spo2_mad=st.spo2_mad,
                    temp_median=st.temp_median,
                    temp_mad=st.temp_mad,
                    sample_count=0,
                    is_default=True,
                )
            )
    db.add_all(rows)
    db.flush()


def seed_demo_accounts(db: Session) -> dict[str, str]:
    """Idempotently seed one demo admin and one demo parent (+ demo child & safe zones)."""
    settings = get_settings()
    result: dict[str, str] = {}

    if not settings.demo_admin_password or not settings.demo_parent_password:
        logger.warning(
            "DEMO_ADMIN_PASSWORD or DEMO_PARENT_PASSWORD not set in environment; skipping demo account seeding."
        )
        return result

    # Seed admin
    admin = db.query(User).filter(User.email == settings.demo_admin_email.lower()).first()
    if admin is None:
        admin = User(
            email=settings.demo_admin_email.lower(),
            password_hash=hash_password(settings.demo_admin_password),
            full_name=settings.demo_admin_name,
            role="admin",
        )
        db.add(admin)
        db.flush()
    result["admin_id"] = admin.id

    # Seed parent
    parent = db.query(User).filter(User.email == settings.demo_parent_email.lower()).first()
    if parent is None:
        parent = User(
            email=settings.demo_parent_email.lower(),
            password_hash=hash_password(settings.demo_parent_password),
            full_name=settings.demo_parent_name,
            role="parent",
        )
        db.add(parent)
        db.flush()
    result["parent_id"] = parent.id

    # Seed demo child owned by demo parent
    child = db.query(Child).filter(Child.id == settings.demo_child_id).first()
    if child is None:
        child = Child(
            id=settings.demo_child_id,
            owner_id=parent.id,
            name=settings.demo_child_name,
            age=settings.demo_child_age,
            age_group=resolve_age_group(settings.demo_child_age),
        )
        db.add(child)
        db.flush()
    elif child.owner_id is None:
        child.owner_id = parent.id
    result["child_id"] = child.id

    ensure_default_baselines(db, child)

    # Seed default safe zones if none exist (align with synthetic metadata if present)
    if db.query(Zone).filter(Zone.child_id == child.id).count() == 0:
        zones_data = None
        meta_path = settings.synthetic_path / "metadata.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                for c in meta.get("children", []):
                    if c.get("child_id") == child.id:
                        zones_data = c.get("zones")
                        break
            except Exception:
                zones_data = None
        if not zones_data:
            zones_data = [
                {"name": "Home", "zone_type": "home", "latitude": 12.9716, "longitude": 77.5946, "radius_meters": 120.0},
                {"name": "School", "zone_type": "school", "latitude": 12.9758, "longitude": 77.5977, "radius_meters": 150.0},
                {"name": "Park", "zone_type": "park", "latitude": 12.9688, "longitude": 77.5972, "radius_meters": 130.0},
            ]
        for z in zones_data:
            db.add(
                Zone(
                    child_id=child.id,
                    name=z["name"],
                    zone_type=z.get("zone_type", "safe"),
                    latitude=float(z["latitude"]),
                    longitude=float(z["longitude"]),
                    radius_meters=float(z["radius_meters"]),
                    active=True,
                    created_by=parent.id,
                )
            )

    if db.query(Contact).filter(Contact.child_id == child.id).count() == 0:
        db.add(
            Contact(
                child_id=child.id,
                name=settings.demo_parent_name,
                relationship_label="Parent",
                phone="+919876543210",
                email=settings.demo_parent_email.lower(),
                priority=1,
                notify_on_warning=True,
                notify_on_emergency=True,
                created_by=parent.id,
            )
        )

    db.commit()
    return result
