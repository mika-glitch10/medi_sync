"""Seed script for MediSync AI.

Seeds two complete, independent datasets into SQLite:
1. "demo"    - Exact 3-facility (A, B, C), 3-medicine (X, Y, Z) hackathon scenario.
2. "network" - Scaled 12-facility, 18-medicine regional health network with weekly
               demand seasonality, noise, and varied expiry/capacity profiles.

Run from project root:
    python -m backend.seed
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.database import Base, SessionLocal, engine
from backend.models.entities import (
    AuditLog,
    Batch,
    ConsumptionLog,
    Facility,
    FacilityDistance,
    Medicine,
    TransferProposal,
)


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _clear_database(db: Session) -> None:
    for model in (
        AuditLog,
        TransferProposal,
        FacilityDistance,
        ConsumptionLog,
        Batch,
        Medicine,
        Facility,
    ):
        db.execute(delete(model))
    db.commit()


def _seed_demo_dataset(db: Session, today: date) -> None:
    dataset = "demo"

    facilities = [
        Facility(
            id="fac-a",
            dataset=dataset,
            code="A",
            name="Metro General Hospital (Facility A)",
            type="hospital",
            lat=12.9716,
            lng=77.5946,
            storage_capacity=500,
            region="Central Metro",
        ),
        Facility(
            id="fac-b",
            dataset=dataset,
            code="B",
            name="Eastside Community Clinic (Facility B)",
            type="clinic",
            lat=12.9850,
            lng=77.6480,
            storage_capacity=400,
            region="East District",
        ),
        Facility(
            id="fac-c",
            dataset=dataset,
            code="C",
            name="North Rural PHC (Facility C)",
            type="PHC",
            lat=13.0420,
            lng=77.5890,
            storage_capacity=350,
            region="North Corridor",
        ),
    ]
    db.add_all(facilities)

    medicines = [
        Medicine(
            id="med-x",
            dataset=dataset,
            code="X",
            name="Medicine X (Amoxicillin 500mg)",
            category="Antibiotic",
            criticality="essential",
            unit="packs",
            supplier_lead_time_days=7,
            unit_price=14.50,
        ),
        Medicine(
            id="med-y",
            dataset=dataset,
            code="Y",
            name="Medicine Y (Insulin Glargine)",
            category="Endocrine",
            criticality="essential",
            unit="vials",
            supplier_lead_time_days=10,
            unit_price=48.00,
        ),
        Medicine(
            id="med-z",
            dataset=dataset,
            code="Z",
            name="Medicine Z (ORS Hydration Kits)",
            category="Electrolytes",
            criticality="high",
            unit="boxes",
            supplier_lead_time_days=5,
            unit_price=8.00,
        ),
    ]
    db.add_all(medicines)
    db.flush()

    # Exact stock matrix:
    # - Medicine X: A=5,  B=100, C=20
    # - Medicine Y: A=80, B=10,  C=15
    # - Medicine Z: A=20, B=15,  C=120
    batches = [
        # Medicine X
        Batch(
            id="demo-bat-x-a1",
            dataset=dataset,
            facility_id="fac-a",
            medicine_id="med-x",
            batch_number="MX-A-2601",
            quantity=5,
            expiry_date=today + timedelta(days=120),
            received_date=today - timedelta(days=30),
        ),
        Batch(
            id="demo-bat-x-b1",
            dataset=dataset,
            facility_id="fac-b",
            medicine_id="med-x",
            batch_number="MX-B-2509",
            quantity=35,
            expiry_date=today + timedelta(days=20),
            received_date=today - timedelta(days=150),
        ),
        Batch(
            id="demo-bat-x-b2",
            dataset=dataset,
            facility_id="fac-b",
            medicine_id="med-x",
            batch_number="MX-B-2511",
            quantity=35,
            expiry_date=today + timedelta(days=45),
            received_date=today - timedelta(days=110),
        ),
        Batch(
            id="demo-bat-x-b3",
            dataset=dataset,
            facility_id="fac-b",
            medicine_id="med-x",
            batch_number="MX-B-2602",
            quantity=30,
            expiry_date=today + timedelta(days=180),
            received_date=today - timedelta(days=20),
        ),
        Batch(
            id="demo-bat-x-c1",
            dataset=dataset,
            facility_id="fac-c",
            medicine_id="med-x",
            batch_number="MX-C-2601",
            quantity=20,
            expiry_date=today + timedelta(days=90),
            received_date=today - timedelta(days=45),
        ),
        # Medicine Y
        Batch(
            id="demo-bat-y-a1",
            dataset=dataset,
            facility_id="fac-a",
            medicine_id="med-y",
            batch_number="MY-A-2510",
            quantity=45,
            expiry_date=today + timedelta(days=22),
            received_date=today - timedelta(days=140),
        ),
        Batch(
            id="demo-bat-y-a2",
            dataset=dataset,
            facility_id="fac-a",
            medicine_id="med-y",
            batch_number="MY-A-2602",
            quantity=35,
            expiry_date=today + timedelta(days=150),
            received_date=today - timedelta(days=25),
        ),
        Batch(
            id="demo-bat-y-b1",
            dataset=dataset,
            facility_id="fac-b",
            medicine_id="med-y",
            batch_number="MY-B-2601",
            quantity=10,
            expiry_date=today + timedelta(days=85),
            received_date=today - timedelta(days=35),
        ),
        Batch(
            id="demo-bat-y-c1",
            dataset=dataset,
            facility_id="fac-c",
            medicine_id="med-y",
            batch_number="MY-C-2601",
            quantity=15,
            expiry_date=today + timedelta(days=100),
            received_date=today - timedelta(days=40),
        ),
        # Medicine Z
        Batch(
            id="demo-bat-z-a1",
            dataset=dataset,
            facility_id="fac-a",
            medicine_id="med-z",
            batch_number="MZ-A-2601",
            quantity=20,
            expiry_date=today + timedelta(days=95),
            received_date=today - timedelta(days=40),
        ),
        Batch(
            id="demo-bat-z-b1",
            dataset=dataset,
            facility_id="fac-b",
            medicine_id="med-z",
            batch_number="MZ-B-2601",
            quantity=15,
            expiry_date=today + timedelta(days=110),
            received_date=today - timedelta(days=30),
        ),
        Batch(
            id="demo-bat-z-c1",
            dataset=dataset,
            facility_id="fac-c",
            medicine_id="med-z",
            batch_number="MZ-C-2510",
            quantity=50,
            expiry_date=today + timedelta(days=18),
            received_date=today - timedelta(days=130),
        ),
        Batch(
            id="demo-bat-z-c2",
            dataset=dataset,
            facility_id="fac-c",
            medicine_id="med-z",
            batch_number="MZ-C-2602",
            quantity=70,
            expiry_date=today + timedelta(days=160),
            received_date=today - timedelta(days=15),
        ),
    ]
    db.add_all(batches)

    # Distance matrix between A, B, C (symmetric directed pairs)
    pair_specs = [
        ("fac-a", "fac-b", 6.2, 0.40, 0.25),
        ("fac-a", "fac-c", 9.5, 0.70, 0.50),
        ("fac-b", "fac-c", 8.0, 0.60, 0.40),
    ]
    distances: list[FacilityDistance] = []
    for f1, f2, km, hrs, days in pair_specs:
        distances.append(
            FacilityDistance(
                dataset=dataset,
                from_facility_id=f1,
                to_facility_id=f2,
                distance_km=km,
                transport_hours=hrs,
                transport_days=days,
            )
        )
        distances.append(
            FacilityDistance(
                dataset=dataset,
                from_facility_id=f2,
                to_facility_id=f1,
                distance_km=km,
                transport_hours=hrs,
                transport_days=days,
            )
        )
    db.add_all(distances)

    # 90 days of consumption history per (facility, medicine).
    # Patterns yield crisp daily demand averages:
    # - A, X: 1.25/day -> 5 units = ~4.0 days to stockout
    # - B, X: 1.00/day -> 100 units, 14d safety = 14, surplus = 86, batch 1 (35 in 20d) wastes ~15
    # - C, X: 1.50/day -> 20 units = 13.3 days (just below 14d safety stock)
    # - A, Y: 1.50/day -> 80 units, batch 1 (45 in 22d) wastes ~12
    # - B, Y: 2.00/day -> 10 units = 5.0 days to stockout
    # - C, Y: 1.75/day -> 15 units = 8.6 days to stockout
    # - A, Z: 2.50/day -> 20 units = 8.0 days to stockout
    # - B, Z: 2.50/day -> 15 units = 6.0 days to stockout
    # - C, Z: 2.00/day -> 120 units, batch 1 (50 in 18d) wastes ~14
    patterns: dict[tuple[str, str], list[float]] = {
        ("fac-a", "med-x"): [1.0, 1.0, 2.0, 1.0],          # mean 1.25
        ("fac-b", "med-x"): [1.0, 1.0, 1.0, 1.0],          # mean 1.00
        ("fac-c", "med-x"): [1.0, 2.0, 1.0, 2.0],          # mean 1.50
        ("fac-a", "med-y"): [1.0, 2.0, 1.0, 2.0],          # mean 1.50
        ("fac-b", "med-y"): [2.0, 2.0, 2.0, 2.0],          # mean 2.00
        ("fac-c", "med-y"): [2.0, 2.0, 1.0, 2.0],          # mean 1.75
        ("fac-a", "med-z"): [2.0, 3.0, 2.0, 3.0],          # mean 2.50
        ("fac-b", "med-z"): [3.0, 2.0, 3.0, 2.0],          # mean 2.50
        ("fac-c", "med-z"): [2.0, 2.0, 2.0, 2.0],          # mean 2.00
    }

    logs: list[ConsumptionLog] = []
    for (fac_id, med_id), cycle in patterns.items():
        for offset in range(90, 0, -1):
            day = today - timedelta(days=offset)
            val = cycle[(90 - offset) % len(cycle)]
            logs.append(
                ConsumptionLog(
                    dataset=dataset,
                    facility_id=fac_id,
                    medicine_id=med_id,
                    date=day,
                    units_used=val,
                )
            )
    db.add_all(logs)
    db.flush()


def _seed_network_dataset(db: Session, today: date) -> None:
    dataset = "network"
    rng = random.Random(42)

    facility_specs = [
        ("nfac-01", "N01", "Victoria Central Hospital", "hospital", 12.9634, 77.5740, 2400, "Central"),
        ("nfac-02", "N02", "Bowring Regional Medical Center", "hospital", 12.9822, 77.6036, 2200, "Central"),
        ("nfac-03", "N03", "Whitefield Specialist Hospital", "hospital", 12.9698, 77.7499, 1800, "East"),
        ("nfac-04", "N04", "Yelahanka District Hospital", "hospital", 13.1007, 77.5963, 1900, "North"),
        ("nfac-05", "N05", "Indiranagar Urban Clinic", "clinic", 12.9784, 77.6408, 900, "East"),
        ("nfac-06", "N06", "Jayanagar Polyclinic", "clinic", 12.9299, 77.5824, 950, "South"),
        ("nfac-07", "N07", "Rajajinagar Health Clinic", "clinic", 12.9982, 77.5530, 850, "West"),
        ("nfac-08", "N08", "Electronic City Clinic", "clinic", 12.8452, 77.6602, 1000, "South"),
        ("nfac-09", "N09", "Hoskote Rural PHC", "PHC", 13.0707, 77.7982, 650, "Outer East"),
        ("nfac-10", "N10", "Nelamangala PHC", "PHC", 13.0998, 77.3937, 600, "Outer West"),
        ("nfac-11", "N11", "Kanakapura Rural PHC", "PHC", 12.5462, 77.4199, 620, "Outer South"),
        ("nfac-12", "N12", "Devanahalli Block PHC", "PHC", 13.2473, 77.7131, 680, "Outer North"),
    ]
    facilities = [
        Facility(
            id=fid,
            dataset=dataset,
            code=code,
            name=name,
            type=ftype,
            lat=lat,
            lng=lng,
            storage_capacity=cap,
            region=reg,
        )
        for fid, code, name, ftype, lat, lng, cap, reg in facility_specs
    ]
    db.add_all(facilities)

    medicine_specs = [
        ("nmed-01", "AMX", "Amoxicillin 500mg", "Antibiotic", "essential", "packs", 7, 14.50),
        ("nmed-02", "INS", "Insulin Glargine", "Endocrine", "essential", "vials", 10, 48.00),
        ("nmed-03", "ORS", "Oral Rehydration Salts", "Electrolytes", "high", "boxes", 4, 8.00),
        ("nmed-04", "EPI", "Epinephrine 1mg/mL", "Emergency", "essential", "ampoules", 12, 32.00),
        ("nmed-05", "AZT", "Azithromycin 250mg", "Antibiotic", "high", "packs", 6, 18.00),
        ("nmed-06", "MET", "Metformin 500mg", "Endocrine", "high", "bottles", 5, 11.00),
        ("nmed-07", "SAL", "Salbutamol Inhaler", "Respiratory", "essential", "inhalers", 8, 22.00),
        ("nmed-08", "PAR", "Paracetamol IV 1g", "Analgesic", "high", "vials", 4, 9.50),
        ("nmed-09", "OXY", "Oxytocin 10 IU", "Maternal Health", "essential", "ampoules", 11, 26.00),
        ("nmed-10", "CEF", "Ceftriaxone 1g IV", "Antibiotic", "essential", "vials", 9, 19.50),
        ("nmed-11", "AML", "Amlodipine 5mg", "Cardiovascular", "normal", "strips", 5, 6.50),
        ("nmed-12", "ATR", "Atorvastatin 20mg", "Cardiovascular", "normal", "strips", 5, 8.50),
        ("nmed-13", "HEP", "Heparin Sodium 5000 IU", "Emergency", "essential", "vials", 14, 38.00),
        ("nmed-14", "DEX", "Dexamethasone 4mg", "Respiratory", "high", "vials", 7, 12.00),
        ("nmed-15", "ART", "Artemether-Lumefantrine", "Antimalarial", "high", "blisters", 10, 16.00),
        ("nmed-16", "TTX", "Tetanus Toxoid Vaccine", "Vaccines", "essential", "vials", 14, 24.00),
        ("nmed-17", "RLV", "Ringer Lactate 500mL", "Electrolytes", "high", "bags", 3, 5.50),
        ("nmed-18", "OMZ", "Omeprazole 20mg", "Gastrointestinal", "normal", "strips", 4, 7.00),
    ]
    medicines = [
        Medicine(
            id=mid,
            dataset=dataset,
            code=code,
            name=name,
            category=cat,
            criticality=crit,
            unit=unit,
            supplier_lead_time_days=lead,
            unit_price=price,
        )
        for mid, code, name, cat, crit, unit, lead, price in medicine_specs
    ]
    db.add_all(medicines)
    db.flush()

    # Full distance matrix between all 12 facilities
    distances: list[FacilityDistance] = []
    for i, f1 in enumerate(facilities):
        for j, f2 in enumerate(facilities):
            if i == j:
                continue
            km = round(max(2.5, _haversine_km(f1.lat, f1.lng, f2.lat, f2.lng) * 1.25), 1)
            hrs = round(0.25 + km / 32.0, 2)
            days = round(max(0.2, hrs / 12.0), 2)  # courier operating hours ~12h/day
            distances.append(
                FacilityDistance(
                    dataset=dataset,
                    from_facility_id=f1.id,
                    to_facility_id=f2.id,
                    distance_km=km,
                    transport_hours=hrs,
                    transport_days=days,
                )
            )
    db.add_all(distances)

    # Weekly demand multipliers (Mon..Sun)
    weekday_mult = [1.22, 1.10, 1.05, 1.02, 1.15, 0.84, 0.62]
    type_scale = {"hospital": 3.2, "clinic": 1.6, "PHC": 1.1}

    batches: list[Batch] = []
    logs: list[ConsumptionLog] = []
    batch_seq = 1

    # Select curated stock profiles so network dataset exhibits critical shortages,
    # near-expiry surpluses, healthy pairs, and capacity-tight scenarios.
    for f_idx, fac in enumerate(facilities):
        base_scale = type_scale[fac.type]
        for m_idx, med in enumerate(medicines):
            mean_daily = round(base_scale * rng.uniform(0.7, 1.9), 2)

            # 90-day consumption history with weekly seasonality + noise
            for offset in range(90, 0, -1):
                day = today - timedelta(days=offset)
                mult = weekday_mult[day.weekday()]
                noise = rng.gauss(0.0, mean_daily * 0.14)
                units = max(0.0, round(mean_daily * mult + noise, 1))
                logs.append(
                    ConsumptionLog(
                        dataset=dataset,
                        facility_id=fac.id,
                        medicine_id=med.id,
                        date=day,
                        units_used=units,
                    )
                )

            # Determine inventory regime deterministically per (facility, medicine)
            selector = (f_idx * 7 + m_idx * 5) % 10
            if selector in (0, 1):
                # Critical shortage: 2 to 5 days of stock
                days_cover = rng.uniform(2.0, 5.2)
                qty = max(3, int(round(mean_daily * days_cover)))
                batches.append(
                    Batch(
                        id=f"net-bat-{batch_seq:04d}",
                        dataset=dataset,
                        facility_id=fac.id,
                        medicine_id=med.id,
                        batch_number=f"N-{med.code}-{batch_seq:04d}",
                        quantity=qty,
                        expiry_date=today + timedelta(days=rng.randint(60, 180)),
                        received_date=today - timedelta(days=rng.randint(15, 45)),
                    )
                )
                batch_seq += 1
            elif selector in (2, 3):
                # Moderate low stock: 6 to 11 days
                days_cover = rng.uniform(6.0, 11.5)
                qty = max(6, int(round(mean_daily * days_cover)))
                batches.append(
                    Batch(
                        id=f"net-bat-{batch_seq:04d}",
                        dataset=dataset,
                        facility_id=fac.id,
                        medicine_id=med.id,
                        batch_number=f"N-{med.code}-{batch_seq:04d}",
                        quantity=qty,
                        expiry_date=today + timedelta(days=rng.randint(70, 210)),
                        received_date=today - timedelta(days=rng.randint(10, 40)),
                    )
                )
                batch_seq += 1
            elif selector in (4, 5):
                # Surplus + near-expiry risk batch + fresh batch
                near_qty = max(15, int(round(mean_daily * rng.uniform(28.0, 45.0))))
                near_exp = rng.randint(12, 26)
                fresh_qty = max(20, int(round(mean_daily * rng.uniform(20.0, 35.0))))
                batches.append(
                    Batch(
                        id=f"net-bat-{batch_seq:04d}",
                        dataset=dataset,
                        facility_id=fac.id,
                        medicine_id=med.id,
                        batch_number=f"N-{med.code}-{batch_seq:04d}",
                        quantity=near_qty,
                        expiry_date=today + timedelta(days=near_exp),
                        received_date=today - timedelta(days=rng.randint(110, 160)),
                    )
                )
                batch_seq += 1
                batches.append(
                    Batch(
                        id=f"net-bat-{batch_seq:04d}",
                        dataset=dataset,
                        facility_id=fac.id,
                        medicine_id=med.id,
                        batch_number=f"N-{med.code}-{batch_seq:04d}",
                        quantity=fresh_qty,
                        expiry_date=today + timedelta(days=rng.randint(120, 240)),
                        received_date=today - timedelta(days=rng.randint(5, 25)),
                    )
                )
                batch_seq += 1
            else:
                # Healthy stock: 22 to 45 days across 2 batches
                qty1 = max(10, int(round(mean_daily * rng.uniform(12.0, 20.0))))
                qty2 = max(10, int(round(mean_daily * rng.uniform(12.0, 25.0))))
                batches.append(
                    Batch(
                        id=f"net-bat-{batch_seq:04d}",
                        dataset=dataset,
                        facility_id=fac.id,
                        medicine_id=med.id,
                        batch_number=f"N-{med.code}-{batch_seq:04d}",
                        quantity=qty1,
                        expiry_date=today + timedelta(days=rng.randint(55, 110)),
                        received_date=today - timedelta(days=rng.randint(30, 70)),
                    )
                )
                batch_seq += 1
                batches.append(
                    Batch(
                        id=f"net-bat-{batch_seq:04d}",
                        dataset=dataset,
                        facility_id=fac.id,
                        medicine_id=med.id,
                        batch_number=f"N-{med.code}-{batch_seq:04d}",
                        quantity=qty2,
                        expiry_date=today + timedelta(days=rng.randint(140, 260)),
                        received_date=today - timedelta(days=rng.randint(5, 20)),
                    )
                )
                batch_seq += 1

    db.add_all(batches)
    db.add_all(logs)
    db.flush()


def seed_all(db: Session, reference_date: date | None = None) -> dict[str, dict[str, int]]:
    """Reset database and seed both 'demo' and 'network' datasets."""
    today = reference_date or date.today()
    _clear_database(db)
    _seed_demo_dataset(db, today)
    _seed_network_dataset(db, today)
    db.commit()

    summary: dict[str, dict[str, int]] = {}
    for ds in ("demo", "network"):
        fac_count = db.query(Facility).filter(Facility.dataset == ds).count()
        med_count = db.query(Medicine).filter(Medicine.dataset == ds).count()
        bat_count = db.query(Batch).filter(Batch.dataset == ds).count()
        log_count = db.query(ConsumptionLog).filter(ConsumptionLog.dataset == ds).count()
        dist_count = db.query(FacilityDistance).filter(FacilityDistance.dataset == ds).count()
        summary[ds] = {
            "facilities": fac_count,
            "medicines": med_count,
            "batches": bat_count,
            "consumption_logs": log_count,
            "distances": dist_count,
        }
    return summary


def main() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        summary = seed_all(db)
    print("MediSync AI database seeded successfully:")
    for ds, counts in summary.items():
        print(f"  [{ds}] {counts}")


if __name__ == "__main__":
    main()
