from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

CATALOG = Path(__file__).resolve().parents[2] / "catalog" / "series.yaml"


class Series(BaseModel):
    id: str = ""
    source: Literal["ecb", "treasury", "yahoo"]
    code: str
    kind: Literal["rate", "price", "param"]
    unit: str
    calendar: str
    lag: int = 0
    step: float
    bounds: tuple[float, float] | None = None
    frozen_exempt: bool = False
    cross: str | None = None
    license: str


def load(path: Path = CATALOG) -> dict[str, Series]:
    raw = yaml.safe_load(path.read_text(encoding="utf8"))["series"]
    out = {k: Series(id=k, **v) for k, v in raw.items()}
    for s in out.values():
        if s.cross and s.cross not in out:
            raise ValueError(f"{s.id}: unknown cross series {s.cross}")
    return out
