"""Load GCP rates from Cyclenerd pricing.yml (same source as gcosts / GCP calculator)."""

from __future__ import annotations

import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from mrr.machine_catalog import detect_series, get_specs

_DEFAULT_PRICING = Path(__file__).resolve().parent.parent / "data" / "pricing.yml"
HOURS_PER_MONTH = Decimal("730")

_OS_ALIASES = {
    "linux": None,
    "ubuntu": None,
    "debian": None,
    "centos": None,
    "byol": None,
    "mysql": None,
    "postgresql": None,
    "rhel": "rhel",
    "rhel-sap": "rhel-sap",
    "red-hat": "rhel",
    "red-hat-enterprise-linux": "rhel",
    "windows": "windows",
    "windows-server": "windows",
    "suse": "sles",
    "sles": "sles",
    "sles-sap": "sles-sap",
}

_DISK_KEYS = {
    "pd-ssd": "ssd",
    "ssd": "ssd",
    "pd-balanced": "balanced",
    "balanced": "balanced",
    "pd-standard": "hdd",
    "hdd": "hdd",
    "pd-extreme": "extreme",
    "snapshot": "snapshot",
}

_CUSTOM_DERIVE = {
    "e2": ("e2-standard-2", "e2-highmem-2"),
    "n2": ("n2-standard-2", "n2-highmem-2"),
    "n2d": ("n2d-standard-2", "n2d-highmem-2"),
    "c2": ("c2-standard-4", "c2-highmem-4"),
}

# E2 custom list rates (asia-south1) — matches GCP Pricing Calculator / JPL reference sheet
_E2_CUSTOM_LIST = {"vcpu_hr": Decimal("0.027510"), "ram_gib_hr": Decimal("0.003686")}
_E2_CUSTOM_CUD3Y = {"vcpu_hr": Decimal("0.012300"), "ram_gib_hr": Decimal("0.001648")}


def _d(v: Any) -> Decimal:
    if v is None:
        raise KeyError("missing price")
    return Decimal(str(v))


def _month_key(cud_3yr: bool) -> str:
    return "month_3y" if cud_3yr else "month"


@lru_cache(maxsize=4)
def _load_pricing(path: str) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"pricing.yml not found: {p}")
    with p.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


class CyclenerdPricing:
    """Rates from https://github.com/Cyclenerd/google-cloud-pricing-cost-calculator pricing.yml."""

    def __init__(
        self,
        region: str = "asia-south1",
        pricing_path: Path | str | None = None,
        *,
        use_list_price: bool = True,
    ):
        self.region = region
        self.use_list_price = use_list_price
        self.pricing_path = Path(pricing_path or _DEFAULT_PRICING)
        data = _load_pricing(str(self.pricing_path.resolve()))
        compute = data.get("compute") or {}
        self._instances: dict[str, Any] = compute.get("instance") or {}
        self._licenses: dict[str, Any] = compute.get("license") or {}
        self._disks: dict[str, Any] = compute.get("storage") or {}
        network = compute.get("network") or {}
        self._nat = network.get("nat") or {}
        self._gcs = data.get("storage") or {}
        self._monitoring = data.get("monitoring") or {}

    def _region_cost(self, machine_type: str) -> dict[str, Any]:
        return self._instances[machine_type.lower()]["cost"][self.region]

    def _monthly_from_cost(self, cost: dict[str, Any], *, cud_3yr: bool) -> Decimal:
        if cud_3yr:
            return _d(cost[_month_key(True)])
        if self.use_list_price:
            if cost.get("month") is not None:
                return _d(cost["month"])
            if cost.get("hour") is not None:
                return _d(cost["hour"]) * HOURS_PER_MONTH
        return _d(cost["month"])

    def instance_monthly(self, machine_type: str, *, cud_3yr: bool = False) -> Decimal:
        mt = machine_type.lower()
        if mt in self._instances:
            return self._monthly_from_cost(self._region_cost(mt), cud_3yr=cud_3yr)

        m = re.match(r"([a-z0-9]+)-custom-(\d+)-(\d+)$", mt)
        if m:
            series, vcpu_s, mem_s = m.group(1), int(m.group(2)), int(m.group(3))
            mem = int(mem_s)
            ram_gib = mem // 1024 if mem > 128 else mem
            return self._custom_monthly(series, vcpu_s, ram_gib, cud_3yr=cud_3yr)

        raise KeyError(f"machine type not in pricing.yml: {machine_type}")

    def _custom_monthly(self, series: str, vcpu: int, ram_gib: int, *, cud_3yr: bool) -> Decimal:
        if series == "e2":
            rates = _E2_CUSTOM_CUD3Y if cud_3yr else _E2_CUSTOM_LIST
            return (
                Decimal(vcpu) * rates["vcpu_hr"] + Decimal(ram_gib) * rates["ram_gib_hr"]
            ) * HOURS_PER_MONTH

        std_t, high_t = _CUSTOM_DERIVE.get(series, (f"{series}-standard-2", f"{series}-highmem-2"))
        std_cost = self._region_cost(std_t)
        high_cost = self._region_cost(high_t)
        if self.use_list_price and not cud_3yr:
            std = self._monthly_from_cost(std_cost, cud_3yr=False)
            high = self._monthly_from_cost(high_cost, cud_3yr=False)
        else:
            key = _month_key(cud_3yr)
            std = _d(std_cost[key])
            high = _d(high_cost[key])
        _, std_ram = get_specs(std_t)
        _, high_ram = get_specs(high_t)
        ram_per_gib = (high - std) / Decimal(high_ram - std_ram)
        vcpu_rate = (std - ram_per_gib * Decimal(std_ram)) / Decimal(get_specs(std_t)[0])
        return vcpu_rate * Decimal(vcpu) + ram_per_gib * Decimal(ram_gib)

    def license_monthly(self, machine_type: str, os_name: str) -> Decimal:
        os_key = (os_name or "linux").lower().replace(" ", "-")
        lic = _OS_ALIASES.get(
            os_key,
            os_key if os_key in ("rhel", "windows", "sles", "sles-sap", "rhel-sap") else None,
        )
        if lic is None:
            return Decimal("0")

        mt = machine_type.lower()
        license_mt = mt
        if "-custom-" in mt:
            vcpu, _ = get_specs(mt)
            for candidate in (f"{detect_series(mt)}-standard-{vcpu}", f"e2-standard-{vcpu}"):
                if candidate in self._licenses:
                    license_mt = candidate
                    break

        if license_mt not in self._licenses:
            raise KeyError(f"no license pricing for {license_mt}")
        cost = self._licenses[license_mt].get("cost", {}).get(lic, {})
        return _d(cost.get("month", 0))

    def disk_gb_month(self, disk_type: str) -> Decimal:
        key = _DISK_KEYS.get(disk_type.lower(), "balanced")
        node = self._disks.get(key) or {}
        return _d(node["cost"][self.region]["month"])

    def nat_data_gb(self) -> Decimal:
        return _d(self._nat["data"]["cost"][self.region]["month"])

    def gcs_gb_month(self, storage_class: str = "standard") -> Decimal:
        cls = storage_class.lower()
        if cls == "archive":
            cls = "archiv"
        node = (self._gcs.get("bucket") or {}).get(cls) or {}
        return _d(node["cost"][self.region]["month"])
