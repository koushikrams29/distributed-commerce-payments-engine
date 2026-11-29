from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from commerce_common.auth import Role

from app.api.routers.ops import require_admin
from app.core.db import get_db
from app.schemas.users import CreateShopperRequest, ShopperAccount
from app.services.auth_service import AuthService, EmailTakenError

# Admin-only: the traffic generator provisions customers through here, and
# nothing else in the system creates accounts over the API.
router = APIRouter(prefix="/users", tags=["users"], dependencies=[Depends(require_admin)])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ShopperAccount)
def create_shopper(body: CreateShopperRequest, db: Session = Depends(get_db)) -> ShopperAccount:
    try:
        user = AuthService(db).create_user(
            email=body.email, password=body.password, role=Role.SHOPPER
        )
    except EmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "email already registered")
    return ShopperAccount.model_validate(user)
