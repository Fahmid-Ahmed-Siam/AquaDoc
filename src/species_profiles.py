"""Species-specific Bangladesh aquaculture thresholds and deduplicated reference stats."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, Tuple


@dataclass(frozen=True)
class SpeciesProfile:
    key: str
    display_name: str
    temp_opt: Tuple[float, float]
    temp_stress: Tuple[float, float]
    ph_opt: Tuple[float, float]
    ph_stress: Tuple[float, float]
    do_min_healthy: float
    do_min_stress: float
    ec_max_healthy: float
    ec_max_stress: float
    turb_max_healthy: float
    turb_max_stress: float
    min_depth_cm: float
    # Summary min/max from 287 deduplicated rows of realfishdataset.csv (Jamalpur, BD)
    ref_ph_range: Tuple[float, float]
    ref_temp_range: Tuple[float, float]
    ref_turb_range: Tuple[float, float]

    def to_dict(self) -> dict:
        return asdict(self)


SPECIES_PROFILES: Dict[str, SpeciesProfile] = {
    "tilapia": SpeciesProfile(
        key="tilapia",
        display_name="Tilapia (Oreochromis niloticus)",
        temp_opt=(24.0, 32.0),
        temp_stress=(18.0, 35.0),
        ph_opt=(6.5, 8.5),
        ph_stress=(5.8, 9.2),
        do_min_healthy=4.5,
        do_min_stress=3.0,
        ec_max_healthy=1500.0,
        ec_max_stress=3000.0,
        turb_max_healthy=60.0,
        turb_max_stress=150.0,
        min_depth_cm=45.0,
        ref_ph_range=(5.6, 9.0),
        ref_temp_range=(17.5, 28.0),
        ref_turb_range=(3.0, 7.2),
    ),
    "rui": SpeciesProfile(
        key="rui",
        display_name="Rui / Rohu (Labeo rohita)",
        temp_opt=(24.0, 32.0),
        temp_stress=(19.0, 35.0),
        ph_opt=(6.8, 8.5),
        ph_stress=(6.0, 9.0),
        do_min_healthy=5.0,
        do_min_stress=3.5,
        ec_max_healthy=1200.0,
        ec_max_stress=2200.0,
        turb_max_healthy=50.0,
        turb_max_stress=120.0,
        min_depth_cm=60.0,
        ref_ph_range=(6.0, 8.9),
        ref_temp_range=(20.87, 35.0),
        ref_turb_range=(3.31, 7.5),
    ),
    "katla": SpeciesProfile(
        key="katla",
        display_name="Katla (Labeo catla)",
        temp_opt=(25.0, 32.0),
        temp_stress=(20.0, 35.0),
        ph_opt=(6.8, 8.5),
        ph_stress=(6.0, 9.0),
        do_min_healthy=5.0,
        do_min_stress=3.5,
        ec_max_healthy=1200.0,
        ec_max_stress=2200.0,
        turb_max_healthy=50.0,
        turb_max_stress=120.0,
        min_depth_cm=60.0,
        ref_ph_range=(6.0, 8.5),
        ref_temp_range=(21.12, 32.0),
        ref_turb_range=(3.6, 5.5),
    ),
    "pangas": SpeciesProfile(
        key="pangas",
        display_name="Pangas (Pangasianodon hypophthalmus)",
        temp_opt=(24.0, 32.0),
        temp_stress=(18.0, 35.0),
        ph_opt=(6.5, 8.5),
        ph_stress=(5.8, 9.2),
        do_min_healthy=4.0,
        do_min_stress=2.5,
        ec_max_healthy=1500.0,
        ec_max_stress=2800.0,
        turb_max_healthy=70.0,
        turb_max_stress=180.0,
        min_depth_cm=60.0,
        ref_ph_range=(6.5, 9.0),
        ref_temp_range=(17.81, 31.0),
        ref_turb_range=(1.0, 6.8),
    ),
    "silverCup": SpeciesProfile(
        key="silverCup",
        display_name="Silver Carp (Hypophthalmichthys molitrix)",
        temp_opt=(22.0, 31.0),
        temp_stress=(18.0, 34.0),
        ph_opt=(6.8, 8.5),
        ph_stress=(6.0, 9.0),
        do_min_healthy=5.0,
        do_min_stress=3.5,
        ec_max_healthy=1200.0,
        ec_max_stress=2200.0,
        turb_max_healthy=50.0,
        turb_max_stress=120.0,
        min_depth_cm=60.0,
        ref_ph_range=(6.0, 8.8),
        ref_temp_range=(21.06, 32.0),
        ref_turb_range=(3.56, 7.0),
    ),
    "karpio": SpeciesProfile(
        key="karpio",
        display_name="Karpio / Common Carp (Cyprinus carpio)",
        temp_opt=(20.0, 30.0),
        temp_stress=(15.0, 34.0),
        ph_opt=(6.8, 8.2),
        ph_stress=(6.0, 9.0),
        do_min_healthy=4.5,
        do_min_stress=3.0,
        ec_max_healthy=1200.0,
        ec_max_stress=2400.0,
        turb_max_healthy=60.0,
        turb_max_stress=140.0,
        min_depth_cm=50.0,
        ref_ph_range=(7.0, 7.5),
        ref_temp_range=(4.0, 35.0),
        ref_turb_range=(5.0, 10.0),
    ),
    "sing": SpeciesProfile(
        key="sing",
        display_name="Shing / Stinging Catfish (Heteropneustes fossilis)",
        temp_opt=(24.0, 32.0),
        temp_stress=(19.0, 35.0),
        ph_opt=(6.5, 8.5),
        ph_stress=(5.8, 9.0),
        do_min_healthy=4.0,
        do_min_stress=2.5,
        ec_max_healthy=1400.0,
        ec_max_stress=2600.0,
        turb_max_healthy=65.0,
        turb_max_stress=160.0,
        min_depth_cm=35.0,
        ref_ph_range=(6.5, 8.5),
        ref_temp_range=(21.0, 32.0),
        ref_turb_range=(3.56, 7.5),
    ),
    "magur": SpeciesProfile(
        key="magur",
        display_name="Magur / Walking Catfish (Clarias batrachus)",
        temp_opt=(24.0, 31.0),
        temp_stress=(19.0, 34.0),
        ph_opt=(6.5, 8.2),
        ph_stress=(5.8, 9.0),
        do_min_healthy=4.0,
        do_min_stress=2.5,
        ec_max_healthy=1400.0,
        ec_max_stress=2600.0,
        turb_max_healthy=65.0,
        turb_max_stress=160.0,
        min_depth_cm=35.0,
        ref_ph_range=(7.1, 7.4),
        ref_temp_range=(21.0, 30.0),
        ref_turb_range=(7.0, 8.0),
    ),
    "koi": SpeciesProfile(
        key="koi",
        display_name="Koi / Climbing Perch (Anabas testudineus)",
        temp_opt=(24.0, 32.0),
        temp_stress=(18.0, 35.0),
        ph_opt=(6.5, 8.5),
        ph_stress=(5.8, 9.0),
        do_min_healthy=4.0,
        do_min_stress=2.5,
        ec_max_healthy=1400.0,
        ec_max_stress=2600.0,
        turb_max_healthy=60.0,
        turb_max_stress=150.0,
        min_depth_cm=35.0,
        ref_ph_range=(5.5, 8.5),
        ref_temp_range=(18.0, 32.0),
        ref_turb_range=(4.0, 6.1),
    ),
    "shrimp": SpeciesProfile(
        key="shrimp",
        display_name="Bagda / Tiger Shrimp (Penaeus monodon)",
        temp_opt=(26.0, 32.0),
        temp_stress=(21.0, 34.5),
        ph_opt=(7.2, 8.5),
        ph_stress=(6.5, 9.0),
        do_min_healthy=5.0,
        do_min_stress=3.5,
        ec_max_healthy=12000.0,
        ec_max_stress=25000.0,
        turb_max_healthy=45.0,
        turb_max_stress=100.0,
        min_depth_cm=55.0,
        ref_ph_range=(6.51, 7.9),
        ref_temp_range=(18.0, 32.0),
        ref_turb_range=(3.6, 15.8),
    ),
    "prawn": SpeciesProfile(
        key="prawn",
        display_name="Golda / Freshwater Prawn (Macrobrachium rosenbergii)",
        temp_opt=(26.0, 31.5),
        temp_stress=(21.0, 34.0),
        ph_opt=(7.0, 8.4),
        ph_stress=(6.4, 9.0),
        do_min_healthy=5.0,
        do_min_stress=3.5,
        ec_max_healthy=2000.0,
        ec_max_stress=4500.0,
        turb_max_healthy=45.0,
        turb_max_stress=100.0,
        min_depth_cm=55.0,
        ref_ph_range=(7.3, 8.3),
        ref_temp_range=(26.0, 32.0),
        ref_turb_range=(4.0, 8.5),
    ),
}


def get_species_profile(name: str | None) -> SpeciesProfile:
    """Case-insensitive species lookup, defaulting to Tilapia."""
    if not name:
        return SPECIES_PROFILES["tilapia"]
    lowered = name.strip().lower()
    for key, profile in SPECIES_PROFILES.items():
        if key.lower() == lowered:
            return profile
    return SPECIES_PROFILES["tilapia"]
