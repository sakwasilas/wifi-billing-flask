from connections import engine, SessionLocal, Base
from models import Plan

def seed_plans():
    db = SessionLocal()
    try:
        plans = [
            ("1 Hour", 60, 10),
            ("3 Hours", 180, 20),
            ("5 Hours", 300, 30),
            ("8 Hours", 480, 100),
        ]

        for name, minutes, amount in plans:
            exists = db.query(Plan).filter_by(name=name).first()
            if not exists:
                db.add(Plan(name=name, minutes=minutes, amount_ksh=amount))

        db.commit()
        print("✅ Plans seeded successfully")
    finally:
        db.close()

if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    print("✅ Tables created successfully")
    seed_plans()