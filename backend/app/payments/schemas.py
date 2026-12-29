from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, SecretStr, model_validator

from app.common.types import DTO


class RechargeTier(DTO):
    amount_fen: int = Field(strict=True, ge=1, le=99_999_999)
    credits: int = Field(strict=True, ge=1, le=2**31 - 1)


class CustomRecharge(DTO):
    min_yuan: int
    max_yuan: int
    credits_per_yuan: int

    def quote(self, yuan: int) -> RechargeTier:
        return RechargeTier(amount_fen=yuan * 100, credits=yuan * self.credits_per_yuan)


STANDARD = CustomRecharge(min_yuan=1, max_yuan=1000, credits_per_yuan=10)
PRESETS = (10, 20, 50, 100)


class AlipayConfig(DTO):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    environment: Literal["sandbox", "production"]
    live_verified: bool = Field(default=False, strict=True)
    app_id: str = Field(pattern=r"^[0-9]{16}$")
    seller_id: str = Field(pattern=r"^[0-9]{16}$")
    origin: str = Field(pattern=r"^https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?$")
    private_key: SecretStr = Field(repr=False, max_length=16384)
    alipay_public_key: SecretStr = Field(repr=False, max_length=8192)
    tiers: Literal["standard"] | list[RechargeTier] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_config(self):
        if self.tiers != "standard" and len({t.amount_fen for t in self.tiers}) != len(self.tiers):
            raise ValueError("Recharge amounts must be unique")
        return self


class AlipayControlView(DTO):
    environment: Literal["sandbox", "production"]
    enabled: bool
    version: int
    blocked: Literal["unconfigured", "no_tiers", "unverified", "merchant_changed"] | None
    trial_status: Literal["available", "pending", "paid"] | None = None
    trial_order_no: str | None = None


class AlipayControlUpdate(DTO):
    environment: Literal["sandbox", "production"]
    enabled: bool = Field(strict=True)
    expected_version: int = Field(strict=True, ge=0)


class RechargeOptions(DTO):
    sandbox: bool
    tiers: list[RechargeTier]
    custom: CustomRecharge | None = None


class RechargeRequest(RechargeTier):
    request_key: UUID


class RechargeOrderView(RechargeTier):
    order_no: str
    status: Literal["pending", "paid", "closed"]
    checkout_url: str | None = None
