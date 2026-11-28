import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from commerce_common.auth import AccessTokenPayload, Role

from app.core.db import get_db
from app.core.security import get_current_user, require_roles
from app.schemas.inventory import ProductDetail, ProductListResponse, ProductRead, RestockRequest
from app.services.inventory_service import InventoryService, ProductNotFoundError

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=ProductListResponse)
def list_products(
    db: Session = Depends(get_db),
    _admin: AccessTokenPayload = Depends(require_roles(Role.ADMIN)),
):
    return ProductListResponse(items=InventoryService(db).list_product_stock())


@router.post("/{product_id}/restock", response_model=ProductRead)
def restock_product(
    product_id: uuid.UUID,
    body: RestockRequest,
    db: Session = Depends(get_db),
    _admin: AccessTokenPayload = Depends(require_roles(Role.ADMIN)),
):
    """Add available units so demos can recover after stock-failure scenarios."""
    try:
        product = InventoryService(db).restock(product_id, add_qty=body.add_qty)
    except ProductNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    return ProductRead.model_validate(product)


@router.get("/{product_id}", response_model=ProductDetail)
def get_product(
    product_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AccessTokenPayload = Depends(get_current_user),
):
    """Any authenticated user may read catalogue fields (needed at checkout).

    Active reservation details stay admin-only so shoppers cannot inspect
    other customers' holds.
    """
    service = InventoryService(db)
    product = service.get_product(product_id)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product not found"
        )

    active = []
    if user.role == Role.ADMIN:
        active = service.list_active_reservations(product_id)

    return ProductDetail(
        id=product.id,
        name=product.name,
        price=product.price,
        stock_qty=product.stock_qty,
        active_reservations=active,
    )
