import json
import os
from pathlib import Path
from typing import Literal, Optional

from dotenv import load_dotenv
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import text
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.migrate import initialize_database
from backend.services.local_catalogue import catalogue_candidates, rank_catalogue_candidates
from backend.services.medicine_chat import search_medicine_labels
from backend.models import (
    Medicine,
    Order,
    OrderItem,
    Prescription,
    Shop,
    User,
)
from backend.security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
load_dotenv()

app = FastAPI(
    title="MediSwift AI API",
    description="Medicine ordering demo with pharmacist review.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5500", "http://localhost:5500"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "uploads/prescriptions"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

initialize_database()
DEMO = os.getenv("MEDISWIFT_DEMO") == "1"


def begin_write(db):
    if db.bind.dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))


def require_demo(checkout: bool = False):
    if not DEMO:
        detail = "Checkout is available in the local demo only" if checkout else "Demo payments are disabled"
        raise HTTPException(403, detail)


def validate_coordinates(latitude, longitude):
    if (latitude is None) != (longitude is None):
        raise HTTPException(422, "Provide both latitude and longitude")


# ---------- Request schemas ----------

class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str
    password: str = Field(min_length=8)
    role: str = "customer"


class LoginRequest(BaseModel):
    email: str
    password: str


class MedicineRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    generic_name: str = Field(min_length=1, max_length=200)
    brand_name: Optional[str] = Field(default=None, max_length=200)
    strength: Optional[str] = Field(default=None, max_length=100)
    dosage_form: Optional[str] = Field(default=None, max_length=100)
    price: float = Field(ge=0.01, le=1_000_000, multiple_of=0.01)
    stock: int = Field(ge=0, le=1_000_000)
    requires_prescription: bool = True
    pharmacy_name: Optional[str] = None


class ShopRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    address: str = Field(min_length=5, max_length=500)
    phone: str = Field(pattern=r"^[+0-9 ()-]{5,40}$")
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class OrderItemRequest(BaseModel):
    medicine_id: int
    quantity: int = Field(gt=0, le=1_000_000)


class OrderRequest(BaseModel):
    items: list[OrderItemRequest] = Field(min_length=1, max_length=100)
    delivery_address: str = Field(min_length=5, max_length=500)
    delivery_latitude: float | None = Field(default=None, ge=-90, le=90)
    delivery_longitude: float | None = Field(default=None, ge=-180, le=180)
    payment_method: Literal["demo_online", "cash_on_delivery"] = "cash_on_delivery"
    prescription_id: Optional[int] = None


class PrescriptionReviewRequest(BaseModel):
    status: Literal["approved_by_pharmacist", "rejected_by_pharmacist", "needs_clarification"]
    pharmacist_notes: str = Field(min_length=3, max_length=1000)


class OrderStatusRequest(BaseModel):
    status: str


class AssignDeliveryRequest(BaseModel):
    delivery_person_id: int


# ---------- Helpers ----------

def user_payload(user: User):
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
    }


def shop_payload(shop):
    if shop is None:
        return None
    return {key: getattr(shop, key) for key in ("id", "name", "address", "phone", "latitude", "longitude")}


def owned_shop(db, user):
    return db.query(Shop).filter_by(owner_id=user.id).first()


def medicine_payload(medicine: Medicine):
    return {
        "id": medicine.id,
        "name": medicine.name,
        "generic_name": medicine.generic_name,
        "brand_name": medicine.brand_name,
        "strength": medicine.strength,
        "dosage_form": medicine.dosage_form,
        "price": medicine.price,
        "stock": medicine.stock,
        "requires_prescription": medicine.requires_prescription,
        "pharmacy_name": medicine.shop.name if medicine.shop else medicine.pharmacy_name,
        "shop_id": medicine.shop_id,
    }


def order_payload(order: Order, user: User):
    return {
        "id": order.id,
        "customer_id": order.customer_id,
        "prescription_id": order.prescription_id if user.role != "delivery_person" else None,
        "prescription_status": order.prescription.status if order.prescription and user.role != "delivery_person" else None,
        "review_notes": order.prescription.pharmacist_notes if order.prescription and user.role != "delivery_person" else None,
        "shop": shop_payload(order.shop),
        "delivery_person": order.delivery_person.name if order.delivery_person else None,
        "delivery_latitude": order.delivery_latitude,
        "delivery_longitude": order.delivery_longitude,
        "payment_method": order.payment_method,
        "payment_status": order.payment_status,
        "courier_payout": order.courier_payout if user.role != "customer" else None,
        "delivery_person_id": order.delivery_person_id,
        "status": order.status,
        "total_amount": order.total_amount,
        "delivery_address": order.delivery_address,
        "created_at": order.created_at.isoformat(),
        "items": [
            {
                "medicine_id": item.medicine_id,
                "name": item.medicine.name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
            }
            for item in order.items if user.role != "delivery_person"
        ],
    }


# ---------- General ----------

@app.get("/api/health")
def health():
    return {"status": "ok"}


# ---------- Authentication ----------

def registration_roles():
    if DEMO:
        return ["customer", "shop_owner", "delivery_person"]
    return ["customer"]


@app.get("/api/config")
def app_config():
    return {
        "demo": DEMO,
        "support_phone": os.getenv("MEDISWIFT_SUPPORT_PHONE"),
        "registration_roles": registration_roles(),
    }



@app.post("/api/auth/register")
def register(
    data: RegisterRequest,
    db: Session = Depends(get_db),
):
    if data.role not in registration_roles():
        raise HTTPException(
            status_code=400,
            detail="Invalid registration role",
        )

    existing = (
        db.query(User)
        .filter(User.email == data.email.lower())
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Email already registered",
        )

    user = User(
        name=data.name,
        email=data.email.lower(),
        password_hash=hash_password(data.password),
        role=data.role,
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return {
        "message": "Registration successful",
        "user": user_payload(user),
    }


@app.post("/api/auth/login")
def login(
    data: LoginRequest,
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .filter(User.email == data.email.lower())
        .first()
    )

    if not user or not verify_password(
        data.password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
        )

    token = create_access_token(user)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user_payload(user),
    }


@app.get("/api/auth/me")
def get_me(user: User = Depends(get_current_user)):
    return user_payload(user)


# ---------- Shops and inventory ----------

@app.get("/api/shops")
def list_shops(db: Session = Depends(get_db)):
    return [shop_payload(shop) for shop in db.query(Shop).order_by(Shop.name).all()]


@app.get("/api/shop")
def get_shop(db: Session = Depends(get_db), user: User = Depends(require_roles("shop_owner"))):
    return shop_payload(owned_shop(db, user))


@app.put("/api/shop")
def save_shop(data: ShopRequest, db: Session = Depends(get_db), user: User = Depends(require_roles("shop_owner"))):
    validate_coordinates(data.latitude, data.longitude)
    begin_write(db)
    db.query(User).filter_by(id=user.id).with_for_update().one()
    shop = owned_shop(db, user)
    if shop is None:
        shop = Shop(owner_id=user.id)
        db.add(shop)
    for key, value in data.model_dump().items():
        setattr(shop, key, value)
    db.commit()
    return shop_payload(shop)


@app.get("/api/medicines")
def list_medicines(search: str = "", shop_id: int | None = None, db: Session = Depends(get_db)):
    query = db.query(Medicine).filter(Medicine.is_active.is_(True), Medicine.shop_id.is_not(None))
    if shop_id is not None:
        query = query.filter_by(shop_id=shop_id)
    if search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(Medicine.name.ilike(term) | Medicine.generic_name.ilike(term) | Medicine.brand_name.ilike(term))
    return [medicine_payload(item) for item in query.order_by(Medicine.name).all()]


@app.get("/api/shop/medicines")
def shop_inventory(db: Session = Depends(get_db), user: User = Depends(require_roles("shop_owner"))):
    query = db.query(Medicine).join(Shop).filter(Shop.owner_id == user.id, Medicine.is_active.is_(True))
    return [medicine_payload(item) for item in query.order_by(Medicine.name).all()]


@app.post("/api/medicines")
def create_medicine(data: MedicineRequest, db: Session = Depends(get_db), user: User = Depends(require_roles("shop_owner"))):
    shop = owned_shop(db, user)
    if shop is None:
        raise HTTPException(409, "Save your pharmacy profile first")
    medicine = Medicine(shop_id=shop.id, **data.model_dump(exclude={"pharmacy_name"}))
    db.add(medicine)
    db.commit()
    return medicine_payload(medicine)


def own_inventory_entry(db, user, medicine_id):
    begin_write(db)
    medicine = db.query(Medicine).join(Shop).filter(
        Medicine.id == medicine_id, Shop.owner_id == user.id, Medicine.is_active.is_(True)
    ).with_for_update(of=Medicine).first()
    if medicine is None:
        raise HTTPException(404, "Medicine not found")
    return medicine


@app.put("/api/medicines/{medicine_id}")
def update_medicine(medicine_id: int, data: MedicineRequest, db: Session = Depends(get_db), user: User = Depends(require_roles("shop_owner"))):
    medicine = own_inventory_entry(db, user, medicine_id)
    for key, value in data.model_dump(exclude={"pharmacy_name"}).items():
        setattr(medicine, key, value)
    db.commit()
    return medicine_payload(medicine)


@app.delete("/api/medicines/{medicine_id}")
def deactivate_medicine(medicine_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles("shop_owner"))):
    medicine = own_inventory_entry(db, user, medicine_id)
    medicine.is_active = False
    db.commit()
    return {"message": "Medicine removed from active catalogue"}


# ---------- Prescription upload and review ----------

@app.post("/api/prescriptions/upload")
def upload_prescription(
    file: UploadFile = File(...),
    preference: str = Form("all_options"),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("customer")),
):
    allowed_types = {
        "image/jpeg",
        "image/png",
        "image/webp",
        "application/pdf",
    }

    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=415,
            detail="Upload a JPG, PNG, WEBP, or PDF prescription",
        )

    # Avoid using the original filename as a filesystem path.
    extension = Path(file.filename or "").suffix.lower()
    if extension not in {".jpg", ".jpeg", ".png", ".webp", ".pdf"}:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file extension",
        )

    safe_filename = f"user_{user.id}_{os.urandom(8).hex()}{extension}"
    destination = UPLOAD_DIR / safe_filename

    content = file.file.read(8 * 1024 * 1024 + 1)
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(413, "Maximum prescription size is 8 MB")
    signatures = {
        ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG\r\n\x1a\n",
        ".webp": b"RIFF", ".pdf": b"%PDF-",
    }
    if not content.startswith(signatures[extension]) or (extension == ".webp" and content[8:12] != b"WEBP"):
        raise HTTPException(415, "The file contents do not match the extension")
    destination.write_bytes(content)

    prescription = Prescription(
        customer_id=user.id,
        file_path=str(destination),
        extracted_text=None,
        ai_candidates=None,
        status="pending_pharmacist_review",
    )

    try:
        db.add(prescription)
        db.commit()
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    return {"id": prescription.id, "status": prescription.status}


@app.post("/api/prescriptions/{prescription_id}/analyze")
def analyze_prescription(
    prescription_id: int,
    extracted_text: str = Form(..., min_length=2, max_length=2000),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("customer")),
):
    lookup = db.query(Prescription).filter_by(id=prescription_id, customer_id=user.id)
    if lookup.first() is None:
        raise HTTPException(404, "Prescription not found")
    if db.query(Order).filter_by(prescription_id=prescription_id).first():
        raise HTTPException(409, "This prescription has already been submitted")
    catalogue = list_medicines(db=db)
    db.rollback()
    matches = catalogue_candidates(extracted_text, catalogue)
    matches, source = rank_catalogue_candidates(extracted_text, matches)
    result = {"matches": matches, "source": source, "requires_pharmacist_review": True}

    begin_write(db)
    prescription = lookup.with_for_update().first()
    if prescription is None:
        raise HTTPException(404, "Prescription not found")
    if db.query(Order).filter_by(prescription_id=prescription.id).first():
        raise HTTPException(409, "This prescription has already been submitted")
    prescription.extracted_text = extracted_text
    prescription.ai_candidates = json.dumps(result)
    db.commit()
    return result


def accessible_prescription(db, user, prescription_id):
    query = db.query(Prescription).filter_by(id=prescription_id)
    if user.role == "customer":
        query = query.filter_by(customer_id=user.id)
    elif user.role == "shop_owner":
        query = query.join(Order).join(Shop).filter(Shop.owner_id == user.id)
    else:
        raise HTTPException(404, "Prescription not found")
    prescription = query.first()
    if prescription is None:
        raise HTTPException(404, "Prescription not found")
    return prescription


@app.get("/api/prescriptions/{prescription_id}/file")
def prescription_file(prescription_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    prescription = accessible_prescription(db, user, prescription_id)
    path = Path(prescription.file_path).resolve()
    if not path.is_relative_to(UPLOAD_DIR.resolve()) or not path.is_file():
        raise HTTPException(404, "Prescription file unavailable")
    return FileResponse(path, filename=f"prescription{path.suffix}", headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"
    })


@app.get("/api/prescriptions/{prescription_id}")
def prescription_details(prescription_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    prescription = accessible_prescription(db, user, prescription_id)
    return {"id": prescription.id, "status": prescription.status, "typed_text": prescription.extracted_text}


# ---------- Orders and delivery ----------

@app.post("/api/orders")
def create_order(data: OrderRequest, db: Session = Depends(get_db), user: User = Depends(require_roles("customer"))):
    require_demo(checkout=True)
    validate_coordinates(data.delivery_latitude, data.delivery_longitude)
    begin_write(db)
    quantities = {}
    for item in data.items:
        quantities[item.medicine_id] = quantities.get(item.medicine_id, 0) + item.quantity
    medicines = db.query(Medicine).filter(
        Medicine.id.in_(quantities), Medicine.is_active.is_(True), Medicine.shop_id.is_not(None)
    ).order_by(Medicine.id).with_for_update().all()
    if len(medicines) != len(quantities):
        raise HTTPException(404, "A medicine is unavailable")
    if len({medicine.shop_id for medicine in medicines}) != 1:
        raise HTTPException(400, "Check out one pharmacy at a time")
    prescription = None
    if data.prescription_id is not None:
        prescription = db.query(Prescription).filter_by(
            id=data.prescription_id, customer_id=user.id
        ).with_for_update().first()
        if prescription is None:
            raise HTTPException(404, "Prescription not found")
        if db.query(Order).filter_by(prescription_id=prescription.id).first():
            raise HTTPException(409, "This prescription has already been submitted")
    if any(medicine.requires_prescription for medicine in medicines) and prescription is None:
        raise HTTPException(400, "Attach a prescription for the pharmacy to review")
    for medicine in medicines:
        if medicine.stock < quantities[medicine.id]:
            raise HTTPException(409, f"Insufficient stock for {medicine.name}")
    total_paise = sum(round(medicine.price * 100) * quantities[medicine.id] for medicine in medicines)
    order = Order(
        customer_id=user.id, shop_id=medicines[0].shop_id, prescription=prescription,
        status="awaiting_prescription_review" if prescription else "placed",
        total_amount=total_paise / 100, delivery_address=data.delivery_address,
        delivery_latitude=data.delivery_latitude, delivery_longitude=data.delivery_longitude,
        payment_method=data.payment_method, payment_status="pending", courier_payout="pending",
    )
    for medicine in medicines:
        quantity = quantities[medicine.id]
        medicine.stock -= quantity
        order.items.append(OrderItem(medicine=medicine, quantity=quantity, unit_price=medicine.price))
    db.add(order)
    db.commit()
    return order_payload(order, user)


@app.get("/api/orders")
def list_orders(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = db.query(Order)
    if user.role == "customer":
        query = query.filter_by(customer_id=user.id)
    elif user.role == "delivery_person":
        query = query.filter_by(delivery_person_id=user.id)
    elif user.role == "shop_owner":
        query = query.join(Shop).filter(Shop.owner_id == user.id)
    else:
        raise HTTPException(403, "Access denied")
    return [order_payload(order, user) for order in query.order_by(Order.id.desc()).all()]


def mutable_order(db, user, order_id):
    require_demo()
    begin_write(db)
    query = db.query(Order).filter(Order.id == order_id, Order.payment_method.is_not(None))
    if user.role == "shop_owner":
        query = query.join(Shop).filter(Shop.owner_id == user.id)
    elif user.role == "delivery_person":
        query = query.filter_by(delivery_person_id=user.id)
    elif user.role == "customer":
        query = query.filter_by(customer_id=user.id)
    else:
        raise HTTPException(403, "Access denied")
    order = query.with_for_update(of=Order).first()
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


def cancel_order(db, order):
    quantities = {item.medicine_id: item.quantity for item in order.items}
    medicines = db.query(Medicine).filter(Medicine.id.in_(quantities)).order_by(Medicine.id).with_for_update().all()
    for medicine in medicines:
        medicine.stock += quantities[medicine.id]
    order.status = "cancelled"
    order.payment_status = "refunded_demo" if order.payment_status == "paid" else "cancelled"
    order.courier_payout = "cancelled"


@app.post("/api/orders/{order_id}/review")
def review_prescription(order_id: int, data: PrescriptionReviewRequest, db: Session = Depends(get_db),
                        user: User = Depends(require_roles("shop_owner"))):
    order = mutable_order(db, user, order_id)
    if order.status != "awaiting_prescription_review" or not order.prescription:
        raise HTTPException(409, "This order is not awaiting review")
    order.prescription.status = data.status
    order.prescription.pharmacist_notes = data.pharmacist_notes
    if data.status == "approved_by_pharmacist":
        order.status = "placed"
    else:
        cancel_order(db, order)
    db.commit()
    return order_payload(order, user)


@app.get("/api/delivery-people")
def delivery_people(db: Session = Depends(get_db), user: User = Depends(require_roles("shop_owner"))):
    return [{"id": courier.id, "name": courier.name} for courier in
            db.query(User).filter_by(role="delivery_person", is_active=True).order_by(User.name).all()]


@app.post("/api/orders/{order_id}/assign-delivery")
def assign_delivery(order_id: int, data: AssignDeliveryRequest, db: Session = Depends(get_db),
                    user: User = Depends(require_roles("shop_owner"))):
    order = mutable_order(db, user, order_id)
    if order.status != "ready_for_pickup":
        raise HTTPException(409, "Mark the order ready before assigning a courier")
    courier = db.query(User).filter_by(id=data.delivery_person_id, role="delivery_person", is_active=True).first()
    if courier is None:
        raise HTTPException(404, "Active delivery person not found")
    order.delivery_person = courier
    order.status = "assigned_to_delivery"
    db.commit()
    return order_payload(order, user)


@app.post("/api/orders/{order_id}/payment")
def submit_payment(order_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles("customer"))):
    order = mutable_order(db, user, order_id)
    if (order.status, order.payment_method, order.payment_status) != ("confirmed", "demo_online", "pending"):
        raise HTTPException(409, "Demo online payment is unavailable at this stage")
    order.payment_status = "submitted"
    db.commit()
    return order_payload(order, user)


@app.post("/api/orders/{order_id}/settlement")
def settle_order(order_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles("shop_owner"))):
    order = mutable_order(db, user, order_id)
    if order.status == "confirmed" and order.payment_method == "demo_online" and order.payment_status == "submitted":
        order.payment_status = "paid"
    elif order.status == "delivered" and order.payment_status == "paid" and order.courier_payout == "pending":
        order.courier_payout = "paid"
    else:
        raise HTTPException(409, "No payment or payout can be accepted at this stage")
    db.commit()
    return order_payload(order, user)


@app.patch("/api/orders/{order_id}/status")
def update_order_status(order_id: int, data: OrderStatusRequest, db: Session = Depends(get_db),
                        user: User = Depends(require_roles("shop_owner", "delivery_person"))):
    order = mutable_order(db, user, order_id)
    transitions = {
        "shop_owner": {
            "awaiting_prescription_review": {"cancelled"},
            "placed": {"confirmed", "cancelled"},
            "confirmed": {"ready_for_pickup", "cancelled"},
        },
        "delivery_person": {
            "assigned_to_delivery": {"delivery_accepted"},
            "delivery_accepted": {"picked_up"},
            "picked_up": {"out_for_delivery"},
            "out_for_delivery": {"delivered"},
        },
    }
    if data.status not in transitions[user.role].get(order.status, set()):
        raise HTTPException(409, f"Cannot change order from {order.status} to {data.status}")
    if data.status == "ready_for_pickup" and order.payment_method == "demo_online" and order.payment_status != "paid":
        raise HTTPException(409, "Accept the demo online payment first")
    if data.status == "cancelled":
        cancel_order(db, order)
    else:
        order.status = data.status
        if data.status == "delivered" and order.payment_method == "cash_on_delivery":
            order.payment_status = "paid"
    db.commit()
    return order_payload(order, user)


class MedicineChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=180)


@app.post("/api/medicine-chat")
def medicine_chat(
    data: MedicineChatRequest,
    user: User = Depends(require_roles("customer")),
):
    return search_medicine_labels(data.question)


FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
