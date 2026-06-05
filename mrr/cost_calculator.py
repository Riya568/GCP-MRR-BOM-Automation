"""Compute and OS cost calculations (Cyclenerd / GCP calculator rates)."""

from decimal import Decimal
from typing import Any

from mrr.machine_catalog import get_specs, is_cloud_sql_machine
from mrr.pricing_engine import HOURS_PER_MONTH, PricingEngine


def _d(v: Any) -> Decimal:
    return Decimal(str(v))


def calculate_server_row(
    server: dict[str, Any],
    engine: PricingEngine,
) -> dict[str, Any]:
    qty = int(server.get("quantity", 1))
    machine_type = server["machine_type"]

    if is_cloud_sql_machine(machine_type):
        vcpu, ram = get_specs(machine_type)
        # Use engine methods that support live GCP Billing API rates
        vcpu_r = engine.get_cloud_sql_vcpu_rate()
        ram_r = engine.get_cloud_sql_ram_rate()
        od = (vcpu * vcpu_r + ram * ram_r) * HOURS_PER_MONTH
        cud = (
            vcpu * engine.get_cloud_sql_vcpu_rate_3yr()
            + ram * engine.get_cloud_sql_ram_rate_3yr()
        ) * HOURS_PER_MONTH
        storage_cost = Decimal("0")
        if server.get("include_storage_in_compute"):
            storage_r = engine.get_managed_rate("cloud_sql_ssd_gb_month", "0.17")
            storage_cost = _d(server.get("storage_gb", 0)) * storage_r
            od += storage_cost
            cud += storage_cost
        return {
            "name": server.get("name", machine_type),
            "quantity": qty,
            "machine_type": machine_type,
            "vcpu": vcpu,
            "ram_gib": ram,
            "os": server.get("os", "mysql"),
            "disk_type": server.get("disk_type", "pd-ssd"),
            "storage_gb": _d(server.get("storage_gb", 0)),
            "compute_od": od * qty,
            "compute_cud": cud * qty,
            "os_od": Decimal("0"),
            "os_cud": Decimal("0"),
            "disk_cost": Decimal("0"),
            "total_od": od * qty,
            "total_cud": cud * qty,
        }

    # Support custom machines specified by cpu/memory fields
    # E.g., machine_type="n2-custom", cpu=4, memory=16 → builds "n2-custom-4-16384"
    custom_cpu = server.get("cpu")
    custom_memory = server.get("memory")
    
    if custom_cpu and custom_memory:
        # User provided custom cpu/memory — construct full machine type
        series = machine_type.lower()
        if "-custom" in series:
            series = series.split("-custom")[0]
        # Convert GiB to MB (memory is expected in MB in custom machine format)
        mem_mb = int(custom_memory) * 1024 if int(custom_memory) < 128 else int(custom_memory)
        machine_type = f"{series}-custom-{int(custom_cpu)}-{mem_mb}"
        vcpu = int(custom_cpu)
        ram_gib = int(custom_memory)
    else:
        vcpu, ram_gib = get_specs(machine_type)

    compute_od = engine.instance_monthly(machine_type, cud_3yr=False) * qty
    compute_cud = engine.instance_monthly(machine_type, cud_3yr=True) * qty
    os_od, os_cud = _os_cost(engine, machine_type, server.get("os", "linux"), qty)

    disk_type = server.get("disk_type", "pd-balanced")
    disk_gb = _d(server.get("storage_gb", 0))
    disk_cost = Decimal("0")
    if server.get("include_disk_in_total", False):
        disk_cost = disk_gb * engine.get_disk_rate(disk_type) * qty

    return {
        "name": server.get("name", machine_type),
        "quantity": qty,
        "machine_type": machine_type,
        "vcpu": vcpu,
        "ram_gib": ram_gib,
        "os": server.get("os", "linux"),
        "disk_type": disk_type,
        "storage_gb": disk_gb,
        "compute_od": compute_od,
        "compute_cud": compute_cud,
        "os_od": os_od,
        "os_cud": os_cud,
        "disk_cost": disk_cost,
        "total_od": compute_od + os_od,
        "total_cud": compute_cud + os_cud,
    }


def _os_cost(
    engine: PricingEngine,
    machine_type: str,
    os_name: str,
    qty: int,
) -> tuple[Decimal, Decimal]:
    try:
        cost = engine.license_monthly(machine_type, os_name) * qty
        return cost, cost
    except KeyError:
        return Decimal("0"), Decimal("0")
