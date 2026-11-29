from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from commerce_common.auth import Role


class CreateShopperRequest(BaseModel):
    """Provisioning only creates shoppers: admin accounts are seeded, never API-made."""

    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    # bcrypt reads at most 72 bytes; the upper bound keeps that limit explicit.
    password: str = Field(min_length=12, max_length=72)


class ShopperAccount(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    role: Role
