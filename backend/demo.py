"""Start the local demo with isolated data and three preconfigured roles."""

import argparse
import os
from pathlib import Path
from secrets import token_urlsafe

DEMO_PASSWORD = "MediSwiftDemo2026!"


def seed_demo():
    from backend.database import SessionLocal
    from backend.models import Medicine, Shop, User
    from backend.security import hash_password

    with SessionLocal.begin() as db:
        accounts = {}
        for prefix, name, role in (
            ("customer", "Demo Customer", "customer"),
            ("pharmacy", "Demo Pharmacist", "shop_owner"),
            ("courier", "Demo Courier", "delivery_person"),
        ):
            email = f"{prefix}@mediswift.demo"
            account = db.query(User).filter_by(email=email).first()
            if account is None:
                account = User(email=email, name=name, role=role, password_hash=hash_password(DEMO_PASSWORD))
                db.add(account)
            accounts[role] = account
        db.flush()
        owner_id = accounts["shop_owner"].id
        if db.query(Shop).filter_by(owner_id=owner_id).first() is not None:
            return
        shop = Shop(
            owner_id=owner_id, name="Green Cross Demo Pharmacy",
            address="10 Demo Market Road, Pune", phone="00000 00001",
            latitude=18.5204, longitude=73.8567,
        )
        db.add(shop)
        for name, price, prescription in (
            ("Demo Saline", 45, False),
            ("Demo Prescription Tablet", 120, True),
        ):
            db.add(Medicine(
                shop=shop, name=name, generic_name=name, brand_name="MediSwift Demo",
                price=price, stock=30, requires_prescription=prescription,
            ))


def configure_demo(data_dir: Path | None = None, ollama_model: str | None = None):
    data_dir = (data_dir or Path(__file__).resolve().parents[1] / ".mediswift-demo").resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ["DATABASE_URL"] = "sqlite:///" + (data_dir / "demo.sqlite3").as_posix()
    os.environ["UPLOAD_DIR"] = str(data_dir / "prescriptions")
    os.environ["JWT_SECRET_KEY"] = token_urlsafe(48)
    os.environ["MEDISWIFT_DEMO"] = "1"
    os.environ["MEDISWIFT_SUPPORT_PHONE"] = "00000 00000 (fictional demo number)"
    os.environ["MEDISWIFT_OLLAMA_MODEL"] = ollama_model or ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--ollama-model", help="Optional installed local Ollama model")
    parser.add_argument("--data-dir", type=Path, help="Directory for the isolated demo database and uploads")
    args = parser.parse_args()

    configure_demo(args.data_dir, args.ollama_model)

    import uvicorn
    from backend.main import app

    seed_demo()
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
