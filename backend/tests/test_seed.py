"""Tests for idempotent seeding of the five core hospitals."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.seed import SEED_HOSPITALS, seed_hospitals
from app.models import DataOrigin, Hospital, HospitalDepartment, HospitalResource


def test_seed_hospitals_is_idempotent_and_non_fabricating(db_session: Session) -> None:
    """Verify seeding creates exactly 5 demo hospitals once without fabricating resources."""
    first_result = seed_hospitals(db_session)
    db_session.commit()

    assert first_result == {"inserted": 5, "existing": 0, "total": 5}

    # Run a second time to verify idempotency
    second_result = seed_hospitals(db_session)
    db_session.commit()

    assert second_result == {"inserted": 0, "existing": 5, "total": 5}

    hospitals = db_session.scalars(select(Hospital)).all()
    assert len(hospitals) == 5

    expected_pairs = {(spec.name, spec.city) for spec in SEED_HOSPITALS}
    actual_pairs = {(h.name, h.city) for h in hospitals}
    assert actual_pairs == expected_pairs

    for hospital in hospitals:
        assert hospital.is_demo_seed is True
        assert hospital.data_origin == DataOrigin.DEMO_SEED
        assert hospital.is_active is True

    # Ensure no departments or resources were fabricated during hospital seeding
    dept_count = db_session.scalar(select(func.count(HospitalDepartment.id)))
    resource_count = db_session.scalar(select(func.count(HospitalResource.id)))
    assert dept_count == 0
    assert resource_count == 0
