"""White label: the same assistant, offered by a partner (a bank, an MFI, a fintech) under its own brand.

A brand is a folder in brands/ with a brand.toml (name, colours, logo, tagline) and, optionally, a
guides/ folder of the partner's own guides (its accounts, loans, fees, how to reach it). Those guides
join the shared money guides, so the assistant can answer questions about the partner's products,
grounded in what the partner wrote, and still say "that isn't in my guides" for anything else.

Pick one with MONEY_AGENT_BRAND=<folder name>, e.g. MONEY_AGENT_BRAND=brightway. Nothing else changes:
the records, tools, safety rules and tests are the same for every brand.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import config

BRANDS_DIR = config.PROJECT_ROOT / "brands"


@dataclass(frozen=True)
class Brand:
    id: str = "default"
    partner: str = ""                     # the company offering it; empty for our own app
    app_title: str = "Money Assistant"
    assistant_name: str = "Money Assistant"
    tagline: str = ("Your friendly helper for everyday money. Tell it what you spend and receive, "
                    "and it keeps track, watches your budgets and warns you early.")
    logo: str = "💰"
    gradient: tuple[str, ...] = ("#2443A8", "#2E58CC", "#1F9D63")
    accent: str = "#2E58CC"
    guides_dir: Path | None = None        # the partner's own guides, added to the shared library

    @property
    def white_label(self) -> bool:
        return bool(self.partner)


def load(brand_id: str | None = None) -> Brand:
    """The brand named by brand_id (or MONEY_AGENT_BRAND). Unknown or empty: our own default brand."""
    brand_id = (brand_id if brand_id is not None else config.BRAND).strip().lower()
    folder = BRANDS_DIR / brand_id
    if not brand_id or brand_id == "default" or not (folder / "brand.toml").is_file():
        return Brand()
    data = tomllib.loads((folder / "brand.toml").read_text(encoding="utf-8"))
    defaults = Brand()
    guides = folder / "guides"
    return Brand(
        id=brand_id,
        partner=str(data.get("partner", "")),
        app_title=str(data.get("app_title", defaults.app_title)),
        assistant_name=str(data.get("assistant_name", defaults.assistant_name)),
        tagline=str(data.get("tagline", defaults.tagline)),
        logo=str(data.get("logo", defaults.logo)),
        gradient=tuple(data.get("gradient", defaults.gradient)),
        accent=str(data.get("accent", defaults.accent)),
        guides_dir=guides if guides.is_dir() else None,
    )


def current() -> Brand:
    return load()


def prompt_intro(brand: Brand) -> str:
    """The first line of the assistant's instructions: who it is, and for whom."""
    if not brand.white_label:
        return "You are a personal money assistant for one person in Ethiopia."
    return (f"You are {brand.assistant_name}, the personal money assistant that {brand.partner} offers its "
            f"customers in Ethiopia. Introduce yourself by that name. For questions about {brand.partner}'s own "
            f"accounts, loans, fees or contacts, answer only from its guides (search_guides), and never promise "
            f"approvals or rates the guides don't state.")
