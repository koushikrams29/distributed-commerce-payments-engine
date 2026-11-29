import uuid
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from commerce_common.observability import setup_observability

from app.api.routers import products, reservations
from app.core.config import settings
from app.core.db import SessionLocal, engine, get_db
from app.events.consumers import start_inventory_event_consumers
from app.services.inventory_service import InventoryService

# (SKU, name, price, opening stock). Prices are in the store's base currency.
_CATALOGUE: tuple[tuple[str, str, str, int], ...] = (
    # Electronics
    ("ELC-HPH-NC-001", "Noise-Cancelling Headphones", "4999.00", 10),
    ("ELC-EAR-PRO-002", "Wireless Earbuds Pro", "2499.00", 25),
    ("ELC-SPK-PBT-003", "Portable Bluetooth Speaker", "1999.00", 18),
    ("ELC-TV-32HD-004", "32-inch HD Smart LED TV", "14999.00", 4),
    ("ELC-CHG-65W-005", "USB-C Fast Charger, 65W", "1199.00", 40),
    ("ELC-KBD-TKL-006", "Mechanical Keyboard, Tenkeyless", "3299.00", 15),
    ("ELC-MSE-WLS-007", "Wireless Optical Mouse", "699.00", 60),
    ("ELC-CAM-1080-008", "1080p Webcam with Dual Microphones", "2799.00", 12),
    ("ELC-SSD-1TB-009", "Portable SSD, 1 TB", "7499.00", 8),
    ("ELC-WCH-HRM-010", "Smartwatch with Heart-Rate Monitor", "3999.00", 20),
    ("ELC-PBK-20K-011", "Power Bank, 20000 mAh", "1499.00", 35),
    ("ELC-CAM-4K-012", "Action Camera, 4K", "9999.00", 6),
    # Home and kitchen
    ("HOM-BTL-STL-500", "Insulated Steel Water Bottle", "899.00", 5),
    ("HOM-CKW-SS5-014", "Stainless Steel Cookware Set, 5-piece", "3499.00", 9),
    ("HOM-PAN-NS-015", "Non-Stick Frying Pan, 26 cm", "799.00", 25),
    ("HOM-KTL-ELC-016", "Electric Kettle, 1.7 L", "1299.00", 18),
    ("HOM-AFR-4L-017", "Air Fryer, 4 L", "5499.00", 7),
    ("HOM-MXG-750-018", "Mixer Grinder, 750 W", "3199.00", 11),
    ("HOM-DNS-24P-019", "Ceramic Dinner Set, 24-piece", "2199.00", 14),
    ("HOM-TWL-CTN4-020", "Cotton Bath Towel Set, 4-piece", "1099.00", 30),
    ("HOM-BSH-QN144-021", "Bedsheet Set, Queen, 144 TC", "1599.00", 22),
    ("HOM-LMP-DSK-022", "LED Desk Lamp with USB Port", "899.00", 26),
    ("HOM-MUG-VIT-023", "Vacuum-Insulated Travel Mug", "549.00", 40),
    ("HOM-PLW-MFM-024", "Memory Foam Pillow", "1299.00", 19),
    # Apparel and footwear
    ("APP-TSH-CTN-025", "Men's Classic Cotton T-Shirt", "449.00", 80),
    ("APP-JNS-RLX-026", "Women's Relaxed-Fit Denim Jeans", "1499.00", 34),
    ("APP-SHO-RUN-027", "Lightweight Running Shoes", "2999.00", 16),
    ("APP-HDY-FLC-028", "Hooded Fleece Sweatshirt", "1199.00", 28),
    ("APP-BPK-CNV-029", "Canvas Backpack, 24 L", "1299.00", 21),
    ("APP-WCH-SS-030", "Analog Wristwatch, Stainless Steel", "2499.00", 10),
    ("APP-SCK-CRW6-031", "Cotton Crew Socks, Pack of 6", "399.00", 90),
    # Sports and outdoors
    ("SPT-YGM-6MM-032", "Yoga Mat, 6 mm, Non-Slip", "899.00", 27),
    ("SPT-DMB-10KG-033", "Adjustable Dumbbell Pair, 10 kg", "3799.00", 6),
    ("SPT-BAT-EW-034", "Cricket Bat, English Willow", "4499.00", 5),
    ("SPT-BND-5LV-035", "Resistance Band Set, 5 Levels", "699.00", 45),
    ("SPT-PK-HIK-036", "Hiking Daypack, 30 L", "2199.00", 9),
    ("SPT-FBL-SZ5-037", "Football, Size 5, Machine-Stitched", "649.00", 33),
    # Stationery
    ("STN-NBK-A5-038", "Hardcover Notebook, A5, 192 Pages", "249.00", 120),
    ("STN-PEN-FNT-039", "Fountain Pen, Medium Nib", "599.00", 25),
    ("STN-GEL-12C-040", "Gel Pen Set, 12 Colours", "349.00", 70),
    # Beauty and personal care
    ("BEA-SRM-VTC-041", "Vitamin C Face Serum, 30 ml", "799.00", 38),
    ("BEA-TBR-ELC-042", "Electric Toothbrush with 2 Heads", "1499.00", 17),
    ("BEA-HDR-1800-043", "Hair Dryer, 1800 W", "1299.00", 13),
    ("BEA-SPF-50-044", "Sunscreen SPF 50, 100 ml", "449.00", 55),
)

# Products that existed before SKU-derived IDs keep the IDs earlier local data
# and Order Service tests refer to.
_FIXED_IDS = {
    "ELC-HPH-NC-001": uuid.UUID("22222222-2222-2222-2222-222222222222"),
    "HOM-BTL-STL-500": uuid.UUID("33333333-3333-3333-3333-333333333333"),
}


def _product_id(sku: str) -> uuid.UUID:
    """Stable across environments: the same SKU always gets the same ID."""
    if sku in _FIXED_IDS:
        return _FIXED_IDS[sku]
    return uuid.uuid5(uuid.NAMESPACE_URL, f"commerce:product:{sku}")


DEV_PRODUCTS = tuple(
    {
        "id": _product_id(sku),
        "sku": sku,
        "name": name,
        "price": Decimal(price),
        "stock_qty": stock_qty,
    }
    for sku, name, price, stock_qty in _CATALOGUE
)


def _seed_dev_products() -> None:
    if not settings.seed_dev_products:
        return

    from app.models import Product

    db = SessionLocal()
    try:
        service = InventoryService(db)
        for item in DEV_PRODUCTS:
            existing = service.products.get_by_id(item["id"])
            if existing is not None:
                continue
            product = Product(
                id=item["id"],
                seed_key=item["sku"],
                name=item["name"],
                price=item["price"],
                stock_qty=item["stock_qty"],
            )
            service.products.add(product)
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _seed_dev_products()
    if settings.use_event_bus:
        start_inventory_event_consumers()
    yield


app = FastAPI(title="Inventory Service", version="0.1.0", lifespan=lifespan)
setup_observability(app, service_name="inventory-service", settings=settings, engine=engine)
app.include_router(products.router)
app.include_router(reservations.router)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/health/db")
def db_health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}
