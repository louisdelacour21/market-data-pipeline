from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

CATALOG = Path(__file__).resolve().parents[2] / "catalog" / "series.yaml"


class Series(BaseModel):
    id: str = ""
    source: Literal["ecb", "treasury", "yahoo", "fred"]
    code: str
    kind: Literal["rate", "price", "param"]
    unit: str
    calendar: str
    lag: int = 0
    step: float
    bounds: tuple[float, float] | None = None
    frozen_exempt: bool = False
    cross: str | None = None  # independent provider of the same quantity (different fixing time): loose tolerance, corroborates jumps
    mirror: str | None = None  # copy of the same upstream file (e.g. FRED republishing the Treasury): tight tolerance, fills holes, never corroborates
    peers: list[str] = []  # related series (same curve, same currency): moves are regressed on them
    license: str


def load(path: Path = CATALOG) -> dict[str, Series]:
    raw = yaml.safe_load(path.read_text(encoding="utf8"))["series"]
    out = {k: Series(id=k, **v) for k, v in raw.items()}
    for s in out.values():
        for ref in [s.cross, s.mirror, *s.peers]:
            if ref and ref not in out:
                raise ValueError(f"{s.id}: unknown series {ref}")
    return out


def neighbors(series: dict) -> dict[str, list[str]]:
    """Independent related series, symmetric: declared peers and independent cross sources, in both directions. Mirrors are copies, not neighbours."""
    nb = {k: set() for k in series}
    for s in series.values():
        for o in [*s.peers, *([s.cross] if s.cross else [])]:
            if o in series:  # a subset of the catalog (tests, bench) simply has fewer neighbours
                nb[s.id].add(o)
                nb[o].add(s.id)
    return {k: sorted(v) for k, v in nb.items()}
