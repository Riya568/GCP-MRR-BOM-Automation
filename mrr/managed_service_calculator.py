"""Managed / surrounding service cost calculations."""

from decimal import Decimal
from typing import Any, Callable

from mrr.machine_catalog import get_specs
from mrr.pricing_engine import HOURS_PER_MONTH, PricingEngine

# ── Hardcoded fallback rates (GCP Calculator / sheet-calibrated) ─────────────
FALLBACK: dict[str, str] = {
    "cloud_sql_mysql_vcpu_hr":    "0.04960",
    "cloud_sql_mysql_ram_gib_hr": "0.00840",
    "cloud_sql_ssd_gb_month":     "0.204",
    "artifact_registry_gb":       "0.01644",
    "dns_zone_month":             "0.20",
    "lb_rule_hr":                 "0.025",      # kept for compatibility
    "cloud_run_vcpu_sec":         "0.000024",
    "cloud_run_mem_gib_sec":      "0.0000025",
    "cloud_run_request_million":  "0.40",
    "logging_gib":                "0.1135",
    "monitoring_mib":             "0.25",       # $0.25/MiB
    "scheduler_job":              "0.002",
    "secret_version_month":       "0.06",
    "secret_access_10k":          "0.03",
    "networking_gib":             "0.12",       # $0.12/GB egress (screenshot verified)
    "backup_gib":                 "0.052",      # snapshot fallback
    "nat_vm_hr":                  "0.0064",
    "nat_data_gb":                "0.045",
    "gcs_class_a_million":        "2.68",
    "gcs_class_b_million":        "2.68",
    "public_ip_in_use_month":     "1.825",      # $0.0025/hr × 730
    "public_ip_unused_month":     "7.30",       # $0.01/hr × 730 (assigned but unused static IP)
    # NGFW Standard tier
    "ngfw_rule_hr":               "0.02",
    "ngfw_data_gib":              "0.01930",
    # SCC
    "scc_vm_month":               "8.33",
}


def _d(v: Any) -> Decimal:
    return Decimal(str(v))


def _override_or_calc(svc: dict, calculated: Decimal) -> Decimal:
    if svc.get("monthly_cost_usd") is not None:
        return _d(svc["monthly_cost_usd"])
    return calculated


# ── Main entry point ──────────────────────────────────────────────────────────

def calculate_managed_row(
    svc: dict[str, Any],
    engine: PricingEngine,
    total_server_count: int = 0,
    total_disk_gb: float = 0.0,
    disk_breakdown: dict[str, float] | None = None,
    region: str = "asia-south1",
) -> dict[str, Any]:
    """Return a dict with name, type, unit_cost, description, total_cost, comment."""
    stype = _resolve_type(svc)
    calc  = _CALCULATORS.get(stype, _unknown_service)

    ctx = dict(
        total_server_count=total_server_count,
        total_disk_gb=total_disk_gb,
        disk_breakdown=disk_breakdown or {},
        region=region,
    )
    od, cud, unit_cost_str, description, comment = calc(svc, engine, **ctx)

    return {
        "name":           svc.get("name", stype),
        "type":           stype,
        "region":         svc.get("region", region if stype not in ("cloud_load_balancing", "load_balancer") else "Global"),
        "description":    description,
        "unit_cost_str":  unit_cost_str,
        "on_demand_usd":  od,
        "cud_3yr_usd":    cud,
        "comment":        comment,
        # legacy keys kept for cost summary
        "details":        svc,
    }


# ── Type resolver ─────────────────────────────────────────────────────────────

def _resolve_type(svc: dict[str, Any]) -> str:
    if svc.get("type"):
        t = svc["type"]
        name = (svc.get("name") or "").lower()
        if t in ("disk_ssd", "disk_balanced", "disk_standard", "persistent_disk") and "cloud sql" in name:
            return "cloud_sql_storage"
        return t
    name = (svc.get("name") or "").lower()
    if "persistent disk" in name or ("disk" in name and ("ssd" in name or "balanced" in name or "bpd" in name or "standard" in name)):
        return "persistent_disk"
    if "backup" in name or "snapshot" in name:
        return "backup"
    if "monitoring" in name:
        return "cloud_monitoring"
    if "public ip" in name or "public_ip" in name or "external ip" in name:
        return "public_ip"
    if "networking" in name or "network" in name or "data transfer" in name:
        return "networking"
    if "load balancer" in name or "lb" == name:
        return "load_balancer"
    if "armor" in name or "armour" in name or "waf" in name:
        return "cloud_armor"
    if "scc" in name or "security command" in name:
        return "scc"
    if "ngfw" in name or "next gen" in name or "next generation firewall" in name:
        return "cloud_ngfw"
    if "logging" in name:
        return "cloud_logging"
    if "nat" in name:
        return "cloud_nat"
    if "scheduler" in name:
        return "cloud_scheduler"
    if "secret" in name:
        return "secret_manager"
    if "dns" in name:
        return "cloud_dns"
    if "artifact" in name or "registry" in name:
        return "artifact_registry"
    if "cloud run" in name or "cloudrun" in name:
        return "cloud_run"
    if "cloud storage" in name or "gcs" in name:
        return "cloud_storage"
    if "cloud sql" in name:
        return "cloud_sql"
    if "fortinet" in name or "firewall license" in name:
        return "fortinet_license"
    if "vm manager" in name:
        return "vm_manager"
    return "custom_note"


# ── Individual calculators ────────────────────────────────────────────────────
# Each returns: (on_demand, cud, unit_cost_str, description_str, comment_str)

def _persistent_disk(
    svc: dict, engine: PricingEngine,
    disk_breakdown: dict = None, total_disk_gb: float = 0.0, **kwargs
) -> tuple:
    """
    Auto-calculate from VMs' disk_breakdown using engine's zonal disk rates.
    """
    breakdown = disk_breakdown or {}

    if not breakdown and total_disk_gb > 0:
        breakdown = {"pd-balanced": total_disk_gb}

    total_cost = Decimal("0")
    desc_parts = []
    _DISK_LABEL = {
        "pd-balanced":  "Zonal BPD",
        "pd-ssd":       "Zonal SSD PD",
        "pd-standard":  "Zonal Standard PD",
        "balanced":     "Zonal BPD",
        "ssd":          "Zonal SSD PD",
        "hdd":          "Zonal Standard PD",
    }
    for dt, gb in breakdown.items():
        rate  = engine.get_zonal_disk_rate(dt)
        cost  = _d(gb) * rate
        label = _DISK_LABEL.get(dt, dt)
        desc_parts.append(f"{gb:.0f}GB {label}")
        total_cost += cost

    total_gb = sum(breakdown.values()) or 1
    blended_rate = total_cost / _d(total_gb)

    description   = ", ".join(desc_parts) if desc_parts else svc.get("description", "")
    unit_cost_str = f"${float(blended_rate):.4f}"
    comment       = ""

    return total_cost, total_cost, unit_cost_str, description, comment


def _backup(
    svc: dict, engine: PricingEngine,
    disk_breakdown: dict = None, total_disk_gb: float = 0.0, **kwargs
) -> tuple:
    """
    Snapshot backup cost = backup_gb × snapshot rate from pricing.yml.

    Priority for backup_gb:
    1. JSON field 'backup_gb'        — explicit GB (same as typing in GCP Calculator)
    2. JSON field 'backup_multiplier' — multiplier × total VM disk GB
       e.g. backup_multiplier: 2 = double of all VM persistent disks
    3. Auto-derived: sum of all VM persistent disks
    """
    snap_rate = engine.get_snapshot_rate()

    if svc.get("backup_gb") is not None:
        backup_gb = _d(svc["backup_gb"])
    elif svc.get("backup_multiplier") is not None:
        breakdown = disk_breakdown or {}
        total = sum(breakdown.values()) if breakdown else total_disk_gb
        backup_gb = _d(total) * _d(svc["backup_multiplier"])
    elif disk_breakdown:
        backup_gb = _d(sum(disk_breakdown.values()))
    else:
        backup_gb = _d(total_disk_gb)

    total_cost    = backup_gb * snap_rate
    description   = f"{float(backup_gb):.0f} GiB"
    unit_cost_str = f"${float(snap_rate):.3f} / GB"
    comment       = "Snapshot Storage"

    return total_cost, total_cost, unit_cost_str, description, comment


def _cloud_monitoring(
    svc: dict, engine: PricingEngine,
    total_server_count: int = 0, **kwargs
) -> tuple:
    """
    50 MiB per server × $0.25/MiB.
    No free tier deduction — charge all MiB as per user requirement.
    """
    MONITORING_RATE = _d(FALLBACK["monitoring_mib"])   # $0.25/MiB
    MIB_PER_SERVER  = _d("50")

    servers    = total_server_count if total_server_count > 0 else int(svc.get("quantity", 1))
    total_mib  = MIB_PER_SERVER * _d(servers)
    total_cost = total_mib * MONITORING_RATE

    description   = f"Metric Volume 50 mib(for each server)"
    unit_cost_str = f"0.25 / Mib"
    comment       = f"{float(total_mib):.0f} Mib total"

    od = _override_or_calc(svc, total_cost)
    return od, od, unit_cost_str, description, comment


def _public_ip(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    """
    Public IP pricing: supports both in-use IPs and assigned-but-unused static IPs.
    - in-use IP: $0.0025/hr => ~$1.825/month
    - assigned but unused static IP: $0.01/hr => ~$7.30/month
    JSON fields supported:
      - `in_use_count` (or `count` / `quantity`)
      - `unused_count` or `assigned_but_unused`
    """
    in_use = int(svc.get("in_use_count", svc.get("count", svc.get("quantity", 0))))
    unused = int(svc.get("unused_count", svc.get("assigned_but_unused", 0)))

    # Prefer engine-managed rates (keeps parity with pricing.yml/cyclenerd)
    rate_in_use = engine.public_ip_in_use_month()
    rate_unused = engine.public_ip_unused_month()

    total = _d(in_use) * rate_in_use + _d(unused) * rate_unused

    parts = []
    if in_use:
        parts.append(f"{in_use} in-use")
    if unused:
        parts.append(f"{unused} assigned-but-unused")
    description   = ", ".join(parts) if parts else "0 standard IP"
    unit_cost_str = f"in-use: ${float(rate_in_use):.3f}, unused: ${float(rate_unused):.2f}"
    comment       = ""

    od = _override_or_calc(svc, total)
    return od, od, unit_cost_str, description, comment


def _networking(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    """Default 100 GB data transfer @ $0.12/GB."""
    gb   = _d(svc.get("data_gb", svc.get("quantity", 100)))
    rate = _d(FALLBACK["networking_gib"])
    total = gb * rate

    description   = f"{float(gb):.0f} GB"
    unit_cost_str = f"{float(rate):.2f}"
    comment       = ""

    od = _override_or_calc(svc, total)
    return od, od, unit_cost_str, description, comment


def _cloud_load_balancing(svc: dict, engine: PricingEngine, region: str = "asia-south1", **kwargs) -> tuple:
    """
    GCP Cloud Load Balancing pricing (Global External LB):
    - Forwarding rules: first 5 rules = $0.025/hr flat (same cost for 1-5 rules)
      Each rule beyond 5 = $0.010/hr
    - Inbound data processed: region-specific $/GiB
    - Outbound data processed: region-specific $/GiB (same rate as inbound)
    Source: https://cloud.google.com/load-balancing/pricing
    """
    rules    = int(svc.get("forwarding_rules", svc.get("load_balancer_count", 1)))
    inbound  = _d(svc.get("inbound_gib", svc.get("inbound_data_gb", 0)))
    outbound = _d(svc.get("outbound_gib", svc.get("outbound_data_gb", 0)))

    # Forwarding rule cost (engine method uses official GCP formula)
    lb_region = svc.get("region", region)
    rule_cost = engine.get_lb_forwarding_rule_cost(rules)

    # Data processing cost (region-specific rate from engine)
    data_rate = engine.get_lb_data_processing_rate(lb_region)
    data_cost = (inbound + outbound) * data_rate

    total = rule_cost + data_cost

    description = (
        f"{rules} Number of forwarding rules, "
        f"{float(inbound):.0f} GB Amount of inbound data\n"
        f"{float(outbound):.0f} GB Amount of outbound data"
    )
    unit_cost_str = f"${float(data_rate):.4f}/GiB data"
    comment       = f"Rules: ${float(rule_cost):.2f} + Data: ${float(data_cost):.2f}"

    od = _override_or_calc(svc, total)
    return od, od, unit_cost_str, description, comment


def _cloud_armor(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    global_req   = _d(svc.get("global_requests_millions", svc.get("global_requests", 0)))
    regional_req = _d(svc.get("regional_requests_millions", svc.get("regional_requests", 0)))
    policies     = _d(svc.get("policies", 0))
    rules        = _d(svc.get("rules", 0))

    req_cost    = (global_req + regional_req) * Decimal("0.69375")
    policy_cost = policies * Decimal("5")
    rule_cost   = rules    * Decimal("1")
    total       = req_cost + policy_cost + rule_cost

    description = (
        f"{float(global_req):.0f} Number of requests (globally-scoped), "
        f"{float(regional_req):.0f} Number of requests (regionally-scoped), "
        f"{float(policies):.0f} Number of security policies, "
        f"{float(rules):.0f} Number of rules"
    )
    unit_cost_str = ""
    comment       = ""

    od = _override_or_calc(svc, total)
    return od, od, unit_cost_str, description, comment


def _scc(svc: dict, engine: PricingEngine, total_server_count: int = 0, **kwargs) -> tuple:
    """Security Command Center — $8.33/VM/month (≈$100/VM/year)."""
    vms   = int(svc.get("protected_vms", svc.get("quantity", total_server_count or 1)))
    rate  = _d(FALLBACK["scc_vm_month"])
    total = _d(vms) * rate

    description   = f"For {vms} VM"
    unit_cost_str = ""
    comment       = ""

    od = _override_or_calc(svc, total)
    return od, od, unit_cost_str, description, comment


def _cloud_ngfw(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    """Cloud NGFW Standard: per-rule + per-GB data."""
    tier   = svc.get("tier", "standard").lower()
    traffic_gb = _d(svc.get("traffic_gb", svc.get("data_gb", 0)))
    rules  = _d(svc.get("firewall_rules", svc.get("rules", 0)))

    if tier == "standard":
        rule_rate = _d("0.02")      # $0.02/rule/hr × 730
        data_rate = _d("0.01930")   # $0.0193/GiB
    else:
        rule_rate = _d("0.10")
        data_rate = _d("0.01930")

    rule_cost = rules * rule_rate * HOURS_PER_MONTH
    data_cost = traffic_gb * data_rate
    total     = rule_cost + data_cost

    description = (
        f"For {tier.title()} Tier, {float(traffic_gb):.0f} GB "
        f"(ingress or egress), {float(rules):.0f} firewall rule"
    )
    unit_cost_str = f"1 Rule = $0.02, 1 GB ~ $0.0193/GiB"
    comment       = ""

    od = _override_or_calc(svc, total)
    return od, od, unit_cost_str, description, comment


# ── Less-common services (kept for compatibility) ─────────────────────────────

def _disk_ssd(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    gb    = _d(svc.get("storage_gb", svc.get("quantity", 0)))
    rate  = engine.get_zonal_disk_rate("pd-ssd")
    total = gb * rate
    return total, total, f"${float(rate):.4f}/GB", f"{float(gb):.0f}GB Zonal SSD PD", ""


def _cloud_sql_storage(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    gb   = _d(svc.get("storage_gb", svc.get("quantity", 0)))
    rate = engine.get_managed_rate("cloud_sql_ssd_gb_month", "0.17")
    total = gb * rate
    return total, total, f"${float(rate):.4f}/GB", f"{float(gb):.0f}GB Cloud SQL SSD storage", ""


def _disk_balanced(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    gb    = _d(svc.get("storage_gb", svc.get("quantity", 0)))
    rate  = engine.get_zonal_disk_rate("pd-balanced")
    total = gb * rate
    return total, total, f"${float(rate):.4f}/GB", f"{float(gb):.0f}GB Zonal BPD", ""


def _artifact_registry(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    gb       = _d(svc.get("storage_gb", svc.get("quantity", 0)))
    billable = max(Decimal("0"), gb - Decimal("0.5"))
    rate     = _d(FALLBACK["artifact_registry_gb"])
    total    = billable * rate
    return _override_or_calc(svc, total), _override_or_calc(svc, total), f"${float(rate):.5f}/GB", f"{float(gb):.0f}GB", ""


def _cloud_dns(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    zones = int(svc.get("zones", svc.get("quantity", 0)))
    rate  = _d(FALLBACK["dns_zone_month"])
    total = _d(zones) * rate
    return total, total, f"${float(rate):.2f}/zone", f"{zones} zones", ""


def _cloud_logging(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    gb    = _d(svc.get("storage_gb", svc.get("quantity", 0)))
    rate  = _d(FALLBACK["logging_gib"])
    total = gb * rate
    return _override_or_calc(svc, total), _override_or_calc(svc, total), f"${float(rate):.4f}/GiB", f"{float(gb):.0f} GiB", ""


def _cloud_scheduler(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    jobs  = int(svc.get("quantity", 0))
    rate  = _d(FALLBACK["scheduler_job"])
    total = _d(jobs) * rate
    return total, total, f"${float(rate):.3f}/job", f"{jobs} jobs", ""


def _cloud_run(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    requests     = _d(svc.get("monthly_requests", 0))
    vcpu         = _d(svc.get("cpu_vcpu", 1))
    mem          = _d(svc.get("memory_gib", 0.5))
    avg_ms       = _d(svc.get("avg_request_ms", 200))
    active_hours = _d(svc.get("active_hours_per_day", 24))
    idle_factor  = active_hours / Decimal("24")

    seconds  = (requests * avg_ms) / Decimal("1000")
    cpu_cost = seconds * vcpu * _d(FALLBACK["cloud_run_vcpu_sec"]) * idle_factor
    mem_cost = seconds * mem  * _d(FALLBACK["cloud_run_mem_gib_sec"]) * idle_factor
    req_cost = (requests / Decimal("1000000")) * _d(FALLBACK["cloud_run_request_million"])
    total    = cpu_cost + mem_cost + req_cost
    od       = _override_or_calc(svc, total)
    return od, od, "", f"{float(requests):,.0f} requests/month", ""


def _cloud_storage(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    """
    GCP Cloud Storage pricing:
    - Storage cost: storage_gb × rate/GB/month
    - Data transfer within Google Cloud: data_transfer_gb × $0.01/GB
    - Class A ops (write): class_a_ops_million × rate
    - Class B ops (read):  class_b_ops_million × rate
    """
    storage_rate = engine.get_managed_rate("cloud_storage_standard", "0.023")
    gb           = _d(svc.get("storage_gb", 0))
    # detect whether transfer was explicitly provided in JSON
    transfer_provided = "data_transfer_gb" in svc
    transfer_gb  = _d(svc.get("data_transfer_gb", 0))
    class_a      = _d(svc.get("class_a_ops_million", 0))
    class_b      = _d(svc.get("class_b_ops_million", 0))

    # Data transfer within Google Cloud = $0.01/GB
    TRANSFER_RATE = _d("0.01")

    storage_cost  = gb * storage_rate
    transfer_cost = transfer_gb * TRANSFER_RATE
    ops_cost      = (class_a * _d(FALLBACK["gcs_class_a_million"])
                     + class_b * _d(FALLBACK["gcs_class_b_million"]))
    total = storage_cost + transfer_cost + ops_cost

    desc_parts = []
    if transfer_gb > 0:
        desc_parts.append(f"Data Transfer within Google Cloud {float(transfer_gb):.0f} GB")
    if gb > 0:
        desc_parts.append(f"Total amount of storage {float(gb):.0f} GB")
    description   = ", ".join(desc_parts) if desc_parts else f"{float(gb):.0f}GB standard storage"
    unit_cost_str = f"${float(storage_rate):.4f}/GB"
    comment       = ""
    if transfer_gb == 0 and not transfer_provided:
        comment = "Data transfer not specified; assumed 0 GB"

    return total, total, unit_cost_str, description, comment


def _cloud_nat(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    vms  = int(svc.get("vm_count", 1))
    data = _d(svc.get("data_gb_per_month", 0))
    gateway_cost = _d(vms) * engine.nat_vm_hr() * HOURS_PER_MONTH
    data_cost    = data * engine.nat_data_gb()
    total = gateway_cost + data_cost
    od = _override_or_calc(svc, total)
    return od, od, "", f"{vms} VMs, {float(data):.0f}GB data", ""


def _secret_manager(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    versions   = int(svc.get("active_versions", svc.get("quantity", 20)))
    access_ops = int(svc.get("access_operations", 20000))
    total = (_d(versions) * _d(FALLBACK["secret_version_month"])
             + (_d(access_ops) / Decimal("10000")) * _d(FALLBACK["secret_access_10k"]))
    od = _override_or_calc(svc, total)
    return od, od, "", f"{versions} versions, {access_ops:,} access ops", ""


def _cloud_sql(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    """
    Cloud SQL Enterprise custom instance cost.
    vCPU + RAM rates from engine (GCP Billing API if available, else official page rates).
    Storage: SSD $0.17/GB/month (asia-south1, Enterprise).
    CUD 3yr: ~45% discount (0.55x).
    """
    itype    = svc.get("instance_type", "db-standard-4")
    vcpu, ram = get_specs(itype)

    # Use engine's API-aware rate methods
    vcpu_r   = engine.get_cloud_sql_vcpu_rate()
    ram_r    = engine.get_cloud_sql_ram_rate()
    compute  = (Decimal(str(vcpu)) * vcpu_r + Decimal(str(ram)) * ram_r) * HOURS_PER_MONTH

    if svc.get("high_availability"):
        compute *= 2

    storage_gb = _d(svc.get("storage_gb", 50))
    storage_r  = engine.get_managed_rate("cloud_sql_ssd_gb_month", "0.17")
    total      = compute + storage_gb * storage_r

    desc = f"{itype}, {float(storage_gb):.0f}GB SSD"
    return total, total * Decimal("0.55"), "", desc, ""


def _fortinet_license(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    count   = int(svc.get("license_count", svc.get("quantity", 2)))
    monthly = _d(svc.get("monthly_cost_per_license", 293.21))
    total   = _d(count) * monthly
    return total, total, f"${float(monthly):.2f}/license", f"{count} licenses", ""


def _vm_manager(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    total = _d(svc.get("monthly_cost_usd", 24.14))
    return total, total, "", "VM Manager", ""


def _unknown_service(svc: dict, engine: PricingEngine, **kwargs) -> tuple:
    od = _override_or_calc(svc, Decimal("0"))
    return od, od, "", svc.get("description", ""), ""


# ── Calculator dispatch table ─────────────────────────────────────────────────

_CALCULATORS: dict[str, Callable] = {
    "persistent_disk":      _persistent_disk,
    "disk_ssd":             _disk_ssd,
    "disk_balanced":        _disk_balanced,
    "backup":               _backup,
    "artifact_registry":    _artifact_registry,
    "cloud_dns":            _cloud_dns,
    "cloud_logging":        _cloud_logging,
    "cloud_monitoring":     _cloud_monitoring,
    "cloud_scheduler":      _cloud_scheduler,
    "cloud_run":            _cloud_run,
    "cloud_storage":        _cloud_storage,
    "cloud_sql_storage":    _cloud_sql_storage,
    "cloud_load_balancing": _cloud_load_balancing,
    "load_balancer":        _cloud_load_balancing,
    "cloud_nat":            _cloud_nat,
    "public_ip":            _public_ip,
    "secret_manager":       _secret_manager,
    "networking":           _networking,
    "cloud_armor":          _cloud_armor,
    "fortinet_license":     _fortinet_license,
    "vm_manager":           _vm_manager,
    "cloud_sql":            _cloud_sql,
    "scc":                  _scc,
    "cloud_ngfw":           _cloud_ngfw,
    "custom_note":          _unknown_service,
}
