"""GCP pricing — same method as GCP Pricing Calculator.

How GCP Calculator works:
- Compute Engine VMs: hourly rate × 730 hours (On-Demand), month_3y key (3yr CUD)
  Rates source: Cyclenerd pricing.yml (weekly sync from GCP public price list)
- Cloud SQL custom instances: vCPU/hr × count + RAM GiB/hr × size, × 730
  Rates source: GCP official pricing page (cloud.google.com/sql/pricing)
- Disks: Zonal BPD/SSD rates × GB × months
  Note: pricing.yml 'balanced' = $0.12 is REGIONAL rate. Zonal BPD = $0.112/GB.
- Snapshot: pricing.yml 'snapshot' rate × GB
- Load Balancer: forwarding rule flat rate + data processing per GiB (region-specific)
  Source: cloud.google.com/load-balancing/pricing
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from mrr.cyclenerd_pricing import CyclenerdPricing

HOURS_PER_MONTH = Decimal("730")

# ── Cloud SQL Enterprise rates (asia-south1 / Mumbai) ─────────────────────────
# Source: cloud.google.com/sql/pricing  — Enterprise edition, Zonal
# Verified via GCP Calculator: db-custom-2 = $121.47/month
# vCPU: $0.0496/hr, RAM: $0.0084/GiB/hr  (asia-south1 ~1.2x us-central1 base)
CLOUD_SQL_RATES: dict[str, str] = {
    "vcpu_hr":            "0.04960",
    "ram_gib_hr":         "0.00840",
    "vcpu_hr_3y":         "0.02728",
    "ram_gib_hr_3y":      "0.00462",
    "ssd_gb_month":       "0.17",     # SSD storage: $0.000232877/GiB/hr × 730 ≈ $0.17/GB
}

# ── Other managed service rates ───────────────────────────────────────────────
MANAGED_RATES: dict[str, str] = {
    "artifact_registry_gb":      "0.01644",
    "dns_zone_month":            "0.20",
    "cloud_run_vcpu_sec":        "0.000024",
    "cloud_run_mem_gib_sec":     "0.0000025",
    "cloud_run_request_million": "0.40",
    "logging_gib":               "0.1135",
    "scheduler_job":             "0.002",
    "secret_version_month":      "0.06",
    "secret_access_10k":         "0.03",
    "gcs_class_a_million":       "2.68",
    "gcs_class_b_million":       "2.68",
    "nat_vm_hr":                 "0.0064",
    "public_ip_in_use_month":    "1.825",
    "public_ip_unused_month":    "7.30",
}

# ── Cloud Load Balancing rates ────────────────────────────────────────────────
# Source: cloud.google.com/load-balancing/pricing
# Global LB: first 5 forwarding rules = $0.025/hr flat (same price for 1-5 rules)
# Each additional rule beyond 5 = $0.010/hr
LB_FORWARDING_RULE_FLAT_HR  = Decimal("0.025")
LB_FORWARDING_RULE_EXTRA_HR = Decimal("0.010")

# Data processing per GiB by region — verified via GCP Calculator
LB_DATA_PROCESSING_BY_REGION: dict[str, str] = {
    "us-central1":          "0.008",
    "us-east1":             "0.008",
    "us-east4":             "0.008",
    "us-west1":             "0.008",
    "us-west2":             "0.008",
    "us-west3":             "0.008",
    "us-west4":             "0.008",
    "europe-west1":         "0.008",
    "europe-west2":         "0.008",
    "europe-west3":         "0.008",
    "europe-west4":         "0.008",
    "europe-west6":         "0.008",
    "europe-north1":        "0.008",
    "asia-east1":           "0.008",
    "asia-east2":           "0.008",
    "asia-northeast1":      "0.008",
    "asia-northeast2":      "0.008",
    "asia-northeast3":      "0.008",
    "asia-south1":          "0.0093",   # Mumbai — GCP Calculator verified ($20.11)
    "asia-south2":          "0.0093",
    "asia-southeast1":      "0.008",
    "asia-southeast2":      "0.012",
    "australia-southeast1": "0.012",
    "southamerica-east1":   "0.012",
    "me-central1":          "0.012",
    "me-central2":          "0.012",
}

# ── Zonal disk rates (GCP Calculator verified, asia-south1) ───────────────────
# Note: pricing.yml 'balanced' key = $0.12 is a regional replicated rate.
# GCP Calculator Zonal BPD = $0.112/GB (2000GB = $224.00 confirmed).
ZONAL_DISK_RATES: dict[str, str] = {
    "pd-balanced":  "0.112",
    "pd-ssd":       "0.1870",
    "pd-standard":  "0.0480",
    "balanced":     "0.112",
    "ssd":          "0.1870",
    "hdd":          "0.0480",
}


def _d(v: str | Decimal) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v))


class PricingEngine:
    def __init__(
        self,
        region: str = "asia-south1",
        base_dir: Path | str | None = None,
        pricing_path: Path | str | None = None,
        pricing_config: dict[str, Any] | None = None,
    ):
        cfg = pricing_config or {}
        self.region = cfg.get("region", region)
        use_list = cfg.get("use_list_price", True)
        path = pricing_path
        if path is None and base_dir is not None:
            path = Path(base_dir) / "data" / "pricing.yml"
        self._cyclenerd = CyclenerdPricing(
            region=self.region,
            pricing_path=path,
            use_list_price=use_list,
        )

    # ── Compute Engine ─────────────────────────────────────────────────────────
    def instance_monthly(self, machine_type: str, *, cud_3yr: bool = False) -> Decimal:
        """VM monthly cost from pricing.yml — same as GCP Calculator."""
        return self._cyclenerd.instance_monthly(machine_type, cud_3yr=cud_3yr)

    def license_monthly(self, machine_type: str, os_name: str) -> Decimal:
        """OS license monthly cost (Windows, RHEL, SLES)."""
        return self._cyclenerd.license_monthly(machine_type, os_name)

    # ── Disks ──────────────────────────────────────────────────────────────────
    def get_disk_rate(self, disk_type: str) -> Decimal:
        """Zonal disk rate for attached VM disks, matching GCP Calculator behavior."""
        return _d(ZONAL_DISK_RATES.get(disk_type.lower(), "0.112"))

    def get_zonal_disk_rate(self, disk_type: str) -> Decimal:
        """Alias for zonal disk rate. Keeps explicit naming for managed-service pricing."""
        return self.get_disk_rate(disk_type)

    def get_snapshot_rate(self) -> Decimal:
        """Snapshot storage rate from pricing.yml."""
        return self._cyclenerd.disk_gb_month("snapshot")

    # ── Cloud SQL ──────────────────────────────────────────────────────────────
    def get_cloud_sql_vcpu_rate(self) -> Decimal:
        """
        Cloud SQL Enterprise vCPU rate/hr.
        Source: cloud.google.com/sql/pricing — asia-south1, Enterprise Zonal.
        Verified: db-custom-2 = $121.47/month on GCP Calculator.
        """
        return _d(CLOUD_SQL_RATES["vcpu_hr"])

    def get_cloud_sql_vcpu_rate_3yr(self) -> Decimal:
        """Cloud SQL Enterprise vCPU rate/hr for 3-year committed use pricing."""
        return _d(CLOUD_SQL_RATES["vcpu_hr_3y"])

    def get_cloud_sql_ram_rate(self) -> Decimal:
        """Cloud SQL Enterprise RAM rate/GiB/hr."""
        return _d(CLOUD_SQL_RATES["ram_gib_hr"])

    def get_cloud_sql_ram_rate_3yr(self) -> Decimal:
        """Cloud SQL Enterprise RAM rate/GiB/hr for 3-year committed use pricing."""
        return _d(CLOUD_SQL_RATES["ram_gib_hr_3y"])

    # ── Cloud Load Balancer ────────────────────────────────────────────────────
    def get_lb_forwarding_rule_cost(self, num_rules: int) -> Decimal:
        """
        GCP LB forwarding rule monthly cost.
        Rule 1-5: flat $0.025/hr (same total for any count 1-5).
        Rule 6+:  each additional = $0.010/hr.
        Source: cloud.google.com/load-balancing/pricing
        """
        if num_rules <= 0:
            return Decimal("0")
        base  = LB_FORWARDING_RULE_FLAT_HR * HOURS_PER_MONTH
        extra = _d(max(0, num_rules - 5)) * LB_FORWARDING_RULE_EXTRA_HR * HOURS_PER_MONTH
        return base + extra

    def get_lb_data_processing_rate(self, region: str | None = None) -> Decimal:
        """Data processing rate per GiB for Cloud LB (region-specific)."""
        r = (region or self.region).lower()
        return _d(LB_DATA_PROCESSING_BY_REGION.get(r, "0.008"))

    # ── Cloud Storage & Networking ────────────────────────────────────────────
    def get_managed_rate(self, key: str, default: str) -> Decimal:
        if key == "cloud_storage_standard":
            return self._cyclenerd.gcs_gb_month("standard")
        return _d(MANAGED_RATES.get(key, default))

    def nat_data_gb(self) -> Decimal:
        return self._cyclenerd.nat_data_gb()

    def nat_vm_hr(self) -> Decimal:
        return _d(MANAGED_RATES["nat_vm_hr"])

    def public_ip_in_use_month(self) -> Decimal:
        """Monthly cost for a standard external IP in-use ($0.0025/hr × 730 ≈ $1.825)."""
        return _d(MANAGED_RATES.get("public_ip_in_use_month", "1.825"))

    def public_ip_unused_month(self) -> Decimal:
        """Monthly cost for an assigned-but-unused static external IP ($0.01/hr × 730 ≈ $7.30)."""
        return _d(MANAGED_RATES.get("public_ip_unused_month", "7.30"))


def fetch_usd_inr_rate() -> Decimal:
    import requests
    resp = requests.get("https://open.er-api.com/v6/latest/USD", timeout=30)
    resp.raise_for_status()
    rate = resp.json().get("rates", {}).get("INR")
    if not rate:
        raise ValueError("USD-INR rate not found from open.er-api.com")
    return Decimal(str(rate))
