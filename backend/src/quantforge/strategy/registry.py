import inspect
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .base import Strategy
from .crossover import MovingAverageCrossover
from .mean_reversion import ZScoreMeanReversion


class StrategyError(Exception):
    pass


@dataclass(frozen=True)
class StrategyInfo:
    name: str
    title: str
    description: str
    factory: type


STRATEGIES = {
    info.name: info
    for info in (
        StrategyInfo(
            MovingAverageCrossover.name,
            "MA crossover",
            "Buys when the fast moving average crosses above the slow one and sells when it crosses back below.",
            MovingAverageCrossover,
        ),
        StrategyInfo(
            ZScoreMeanReversion.name,
            "Mean reversion",
            "Buys when the price falls far below its recent average and sells when it returns to the average.",
            ZScoreMeanReversion,
        ),
    )
}


def defaults(name: str) -> dict:
    info = _info(name)
    return {key: param.default for key, param in inspect.signature(info.factory).parameters.items()}


def describe() -> list[dict]:
    return [
        {
            "name": info.name,
            "title": info.title,
            "description": info.description,
            "params": {key: str(value) for key, value in defaults(info.name).items()},
        }
        for info in STRATEGIES.values()
    ]


def build_strategy(name: str, /, **params: str | int | Decimal) -> Strategy:
    info = _info(name)
    known = defaults(name)
    unknown = set(params) - set(known)
    if unknown:
        raise StrategyError(f"{name} has no parameter {', '.join(sorted(unknown))}")
    values = {}
    for key, raw in params.items():
        kind = type(known[key])
        try:
            value = kind(raw)
        except (TypeError, ValueError, InvalidOperation) as e:
            raise StrategyError(f"{key} must be {'a whole number' if kind is int else 'a number'}") from e
        if isinstance(value, Decimal) and not value.is_finite():
            raise StrategyError(f"{key} must be a number")
        values[key] = value
    try:
        return info.factory(**values)
    except ValueError as e:
        raise StrategyError(str(e)) from e


def _info(name: str) -> StrategyInfo:
    info = STRATEGIES.get(name)
    if info is None:
        raise StrategyError(f"{name!r} is not a strategy; use one of {', '.join(STRATEGIES)}")
    return info
