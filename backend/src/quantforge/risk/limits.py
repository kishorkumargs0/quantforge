from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class RiskLimits:
    max_order_value: Decimal = Decimal("5000")
    max_position_pct: Decimal = Decimal("0.10")
    max_exposure_pct: Decimal = Decimal("0.50")
    daily_loss_pct: Decimal = Decimal("0.02")
    max_positions: int = 5

    def __post_init__(self) -> None:
        if not self.max_order_value.is_finite() or not self.max_order_value > 0:
            raise ValueError("max_order_value must be above 0")
        for name in ("max_position_pct", "max_exposure_pct", "daily_loss_pct"):
            value = getattr(self, name)
            if not value.is_finite() or not 0 < value <= 1:
                raise ValueError(f"{name} must be above 0 and at most 1")
        if self.max_position_pct > self.max_exposure_pct:
            raise ValueError("max_position_pct cannot be larger than max_exposure_pct")
        if self.max_positions < 1:
            raise ValueError("max_positions must be at least 1")

    @classmethod
    def from_settings(cls, settings) -> "RiskLimits":
        return cls(
            max_order_value=Decimal(settings.risk_max_order_value),
            max_position_pct=Decimal(settings.risk_max_position_pct),
            max_exposure_pct=Decimal(settings.risk_max_exposure_pct),
            daily_loss_pct=Decimal(settings.risk_daily_loss_pct),
            max_positions=int(settings.risk_max_positions),
        )
