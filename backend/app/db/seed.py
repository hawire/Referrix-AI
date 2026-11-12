"""Idempotent seed process for the five initial registered hospitals."""

from dataclasses import dataclass
import sys
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_session_factory, transaction_scope
from app.models.enums import DataOrigin
from app.models.hospital import Hospital

SEED_NAMESPACE = uuid.UUID("7f3b5f40-2a1e-4d5e-9d6a-0c8e7a1f3100")


@dataclass(frozen=True)
class HospitalSeedSpec:
    """Deterministic specification for a seeded network hospital."""

    code: str
    name: str
    city: str
    region: str
    facility_level: str


SEED_HOSPITALS: tuple[HospitalSeedSpec, ...] = (
    HospitalSeedSpec(
        code="UOG-CSH",
        name="University of Gondar Comprehensive Specialized Hospital",
        city="Gondar",
        region="Amhara",
        facility_level="Comprehensive Specialized Hospital",
    ),
    HospitalSeedSpec(
        code="FH-CSH",
        name="Felege Hiwot Comprehensive Specialized Hospital",
        city="Bahir Dar",
        region="Amhara",
        facility_level="Comprehensive Specialized Hospital",
    ),
    HospitalSeedSpec(
        code="TASH",
        name="Tikur Anbessa Specialized Hospital",
        city="Addis Ababa",
        region="Addis Ababa",
        facility_level="Specialized Hospital",
    ),
    HospitalSeedSpec(
        code="DM-CSH",
        name="Debre Markos Comprehensive Specialized Hospital",
        city="Debre Markos",
        region="Amhara",
        facility_level="Comprehensive Specialized Hospital",
    ),
    HospitalSeedSpec(
        code="DB-CSH",
        name="Debre Berhan Comprehensive Specialized Hospital",
        city="Debre Berhan",
        region="Amhara",
        facility_level="Comprehensive Specialized Hospital",
    ),
)


def deterministic_hospital_uuid(code: str) -> uuid.UUID:
    """Return a deterministic UUIDv5 derived from a hospital's unique code."""
    return uuid.uuid5(SEED_NAMESPACE, f"hospital:{code}")


def seed_hospitals(session: Session) -> dict[str, int]:
    """Idempotently register the five core hospitals without fabricating resources."""
    inserted = 0
    existing = 0

    for spec in SEED_HOSPITALS:
        hospital = session.scalar(
            select(Hospital).where((Hospital.code == spec.code) | (Hospital.name == spec.name))
        )
        if hospital is not None:
            existing += 1
            continue

        session.add(
            Hospital(
                id=deterministic_hospital_uuid(spec.code),
                code=spec.code,
                name=spec.name,
                city=spec.city,
                region=spec.region,
                country="Ethiopia",
                facility_level=spec.facility_level,
                is_active=True,
                is_demo_seed=True,
                data_origin=DataOrigin.DEMO_SEED,
                notes=(
                    "Initial network hospital seed record. Operational departments, "
                    "specialties, and resource capacities must be explicitly registered "
                    "and verified separately."
                ),
            )
        )
        inserted += 1

    return {
        "inserted": inserted,
        "existing": existing,
        "total": len(SEED_HOSPITALS),
    }


def main() -> int:
    """Execute idempotent hospital seeding via configured DATABASE_URL."""
    session_factory = get_session_factory()
    with session_factory() as session:
        with transaction_scope(session):
            summary = seed_hospitals(session)
    print(
        f"Hospital seed complete: inserted={summary['inserted']}, "
        f"existing={summary['existing']}, expected_total={summary['total']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
