"""Machine type vCPU/RAM specs and series detection."""

import re
from typing import Tuple

PREDEFINED: dict[str, Tuple[int, int]] = {
    "e2-micro": (2, 1),
    "e2-small": (2, 2),
    "e2-medium": (2, 4),
    "e2-standard-2": (2, 8),
    "e2-standard-4": (4, 16),
    "e2-standard-8": (8, 32),
    "n2-standard-2": (2, 8),
    "n2-standard-4": (4, 16),
    "n2-standard-8": (8, 32),
    "c2-standard-4": (4, 16),
    "c2-standard-8": (8, 32),
    "db-standard-1": (1, 3),
    "db-standard-2": (2, 7),
    "db-standard-4": (4, 15),
    "db-standard-8": (8, 30),
    "db-custom-2": (2, 8),
    "db-custom-4": (4, 16),
}


def get_specs(machine_type: str) -> Tuple[int, int]:
    key = machine_type.strip().lower()
    if key in PREDEFINED:
        return PREDEFINED[key]

    # db-custom-2 or db-custom-2-7680
    m = re.match(r"db-custom-(\d+)(?:-(\d+))?$", key)
    if m:
        vcpu = int(m.group(1))
        if m.group(2):
            mem_mib = int(m.group(2))
            ram_gib = mem_mib // 1024 if mem_mib > 128 else mem_mib
        else:
            ram_gib = vcpu * 4
        return vcpu, ram_gib

    # n2-custom-2-10240, e2-custom-4-8192, n2d-custom-4-16384, etc.
    m = re.match(r"([a-z0-9]+)-custom-(\d+)-(\d+)$", key)
    if m:
        vcpu = int(m.group(2))
        mem_mib = int(m.group(3))
        ram_gib = mem_mib // 1024 if mem_mib > 128 else mem_mib
        return vcpu, ram_gib

    # n2-standard-4, n2-highmem-8, etc.
    m = re.match(r"(?:[a-z0-9]+)-(?:standard|highmem)-(\d+)$", key)
    if m:
        vcpu = int(m.group(1))
        if "highmem" in key:
            return vcpu, vcpu * 8
        return vcpu, vcpu * 4

    return 2, 8


def detect_series(machine_type: str) -> str:
    mt = machine_type.strip().lower()
    if "e2-custom" in mt or mt.startswith("e2-custom"):
        return "e2_custom"
    for series in ("n2d", "n2", "c2d", "c2", "c3", "n4", "t2d", "m1", "e2"):
        if mt.startswith(series + "-") or mt.startswith(series):
            return series
    return "e2"


def is_cloud_sql_machine(machine_type: str) -> bool:
    return machine_type.strip().lower().startswith("db-")
