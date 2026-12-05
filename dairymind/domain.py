
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

QATAR = timezone(timedelta(hours=3))
START = datetime(2026, 7, 1, 6, tzinfo=QATAR)
SEED = 247
PRODUCTS = {
    "milk": {"name": "Fresh milk", "shelf": 6, "raw": 1, "price": 5.5, "cost": 1.65, "energy": .07, "risk_c": 5.},
    "yogurt": {"name": "Yogurt", "shelf": 15, "raw": 1.05, "price": 7.5, "cost": 2.2, "energy": .12, "risk_c": 5.5},
    "cheese": {"name": "Fresh cheese", "shelf": 22, "raw": 4.2, "price": 21, "cost": 7.5, "energy": .22, "risk_c": 6.},
    "raw": {"name": "Raw milk", "shelf": 3, "raw": 1, "price": 2.8, "cost": 1.3, "energy": .02, "risk_c": 5.},
}
FINISHED = ("milk", "yogurt", "cheese")
COMPANIES = {
    "hayat": {"name": "Hayat Dairy", "region": "Doha", "capacity": 14800, "supply": 16200, "storage": 40000, "transport": 15200, "lat": 25.286, "lon": 51.532, "reliability": .96},
    "safa": {"name": "Safa Milkworks", "region": "Al Rayyan", "capacity": 10500, "supply": 15500, "storage": 36000, "transport": 14100, "lat": 25.292, "lon": 51.424, "reliability": .94},
    "lulwa": {"name": "Lulwa Dairy", "region": "Al Wakrah", "capacity": 8200, "supply": 12000, "storage": 25500, "transport": 9500, "lat": 25.166, "lon": 51.597, "reliability": .92},
    "naseem": {"name": "Naseem Cultured Foods", "region": "Al Khor", "capacity": 6900, "supply": 8900, "storage": 21000, "transport": 7400, "lat": 25.679, "lon": 51.497, "reliability": .89},
    "waha": {"name": "Waha Dairy Co.", "region": "Dukhan", "capacity": 5900, "supply": 7600, "storage": 18200, "transport": 6500, "lat": 25.429, "lon": 50.784, "reliability": .88},
}
# Thresholds are fictional operating bands for the model. Receiving, process,
# packaging and dispatch are room temperatures; cold and tanks track product.
ZONES = {
    "receiving": {"name": "Milk receiving", "target": 17., "limit": 23., "mass": 32., "leak": 1.8, "cool": 105., "cop": 3.3, "heat": 9., "kind": "Air handler"},
    "tanks": {"name": "Raw milk tanks", "target": 3., "limit": 5., "mass": 31., "leak": .49, "cool": 50., "cop": 2.8, "heat": 4., "kind": "Glycol chiller"},
    "process": {"name": "Pasteurization", "target": 22., "limit": 29., "mass": 41., "leak": 1.9, "cool": 104., "cop": 3.2, "heat": 16., "kind": "Air handler"},
    "pack": {"name": "Packaging line", "target": 16., "limit": 22., "mass": 34., "leak": 1.65, "cool": 105., "cop": 3.1, "heat": 12., "kind": "Air handler"},
    "cold": {"name": "Cold storage", "target": 3., "limit": 5., "mass": 39., "leak": .69, "cool": 76., "cop": 2.6, "heat": 5., "kind": "Refrigeration rack"},
    "dispatch": {"name": "Dispatch bay", "target": 15., "limit": 22., "mass": 31., "leak": 1.7, "cool": 106., "cop": 3., "heat": 8., "kind": "Air handler"},
}
LOCATIONS = {
    "Doha": (25.286, 51.532), "Riyadh": (24.714, 46.675), "Dubai": (25.205, 55.271),
    "Muscat": (23.588, 58.383), "Manama": (26.224, 50.587), "Kuwait City": (29.376, 47.977),
}
SUPPLIERS = (
    {"id": "SUP-QA", "name": "Peninsula Milk Cooperative", "route": "Qatar domestic", "share": .56, "reliability": .96},
    {"id": "SUP-SA", "name": "Najd Dairy Ingredients", "route": "Abu Samra land corridor", "share": .32, "reliability": .91},
    {"id": "SUP-PORT", "name": "Gulf Cold Freight", "route": "Hamad Port", "share": .12, "reliability": .9},
)

class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    preset: str = Field("normal", max_length=30)
    ambient: float = Field(38, ge=10, le=60)
    heatwave: float = Field(0, ge=0, le=14)
    demand: float = Field(1, ge=.25, le=2)
    capacity: float = Field(1, ge=.2, le=1.35)
    efficiency: float = Field(1, ge=.25, le=1)
    electricity: float = Field(.24, ge=.01, le=2)
    raw_supply: float = Field(1, ge=0, le=1.3)
    disruption: float = Field(0, ge=0, le=1)
    delay: float = Field(0, ge=0, le=72)
    surplus: int = Field(0, ge=0, le=15000)
    sensor_fault: bool = False
    location: Literal["Doha", "Riyadh", "Dubai", "Muscat", "Manama", "Kuwait City"] = "Doha"

PRESETS = {
    "normal": ("Normal operations", {}),
    "heatwave": ("Extreme GCC heatwave", {"ambient": 40, "heatwave": 8, "demand": 1.12}),
    "failure": ("Refrigeration failure", {"efficiency": .27}),
    "demand_drop": ("Unexpected demand decrease", {"demand": .54, "surplus": 2500}),
    "disruption": ("Regional supply disruption", {"raw_supply": .65, "disruption": .7, "delay": 5}),
    "collaboration": ("Industrial collaboration", {"raw_supply": .48, "demand": 1.19, "disruption": .35}),
    "combined": ("Combined industrial crisis", {"ambient": 40, "heatwave": 8, "demand": 1.32, "efficiency": .56, "raw_supply": .52, "disruption": .67, "delay": 3}),
}

def preset(name):
    return Scenario(preset=name, **PRESETS[name][1])

def timestamp(hour):
    return START + timedelta(hours=hour)

def bounded(value, minimum, maximum):
    return max(minimum, min(maximum, value))

def risk_band(temperature, spec):
    if temperature > spec["limit"] + 2:
        return "critical"
    if temperature > spec["limit"]:
        return "elevated"
    if temperature > (spec["limit"] + spec["target"]) / 2:
        return "warning"
    return "cold" if temperature < spec["target"] - .5 else "normal"
