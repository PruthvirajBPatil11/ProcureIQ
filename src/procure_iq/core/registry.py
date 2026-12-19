
"""Explicit model/data/optimizer registry, without dynamic imports."""

from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class Registry(Generic[T]):
    def __init__(self) -> None:
        self._factories: dict[str, Callable[[], T]] = {}

    def register(self, name: str, factory: Callable[[], T]) -> None:
        if not name.strip():
            raise ValueError("registry key cannot be empty")
        if name in self._factories:
            raise ValueError(f"duplicate registration: {name}")
        self._factories[name] = factory

    def create(self, name: str) -> T:
        try:
            factory = self._factories[name]
        except KeyError as exc:
            raise LookupError(f"unregistered implementation: {name}") from exc
        return factory()

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._factories))
