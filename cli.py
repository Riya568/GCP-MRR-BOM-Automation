from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from mrr.cost_calculator import calculate_server_row
from mrr.excel_renderer import build_workbook
from mrr.managed_service_calculator import calculate_managed_row
from mrr.pricing_engine import PricingEngine, fetch_usd_inr_rate


def load_input(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8-sig") as f:
        return json.load(f)


def cmd_generate(args: argparse.Namespace) -> None:
    data = load_input(Path(args.input))
    project = data.get("project_name", "Project")
    region = data.get("region", "asia-south1")

    pricing_yml = Path(args.pricing) if getattr(args, "pricing", None) else None
    pricing_cfg = data.get("pricing") or {"use_list_price": True, "region": region}
    engine = PricingEngine(
        region=region,
        pricing_path=pricing_yml,
        pricing_config=pricing_cfg,
    )

    # Support both "servers" and "instances" key in JSON
    servers_raw = data.get("servers") or data.get("instances") or []

    # Total server count (sum of quantities) for Cloud Monitoring per-server calc
    total_server_count = sum(int(s.get("quantity", 1)) for s in servers_raw)

    # Disk breakdown per type: {disk_type -> total_gb} across all VMs (qty * storage_gb)
    # Used for: Persistent Disk line item and Backup (snapshot) calculation
    disk_breakdown: dict[str, float] = {}
    for s in servers_raw:
        qty = int(s.get("quantity", 1))
        gb  = float(s.get("storage_gb", 0))
        dt  = s.get("disk_type", "pd-balanced").lower()
        disk_breakdown[dt] = disk_breakdown.get(dt, 0.0) + qty * gb

    total_disk_gb = sum(disk_breakdown.values())

    server_names = {s.get("name", "").lower() for s in servers_raw}
    managed_services = list(data.get("managed_services") or data.get("surrounding_services") or [])
    managed_services = [
        s for s in managed_services
        if not (s.get("type") == "cloud_sql" and s.get("name", "").lower() in server_names)
    ]

    compute_rows = [calculate_server_row(s, engine) for s in servers_raw]
    managed_rows = [calculate_managed_row(
        s, engine,
        total_server_count=total_server_count,
        total_disk_gb=total_disk_gb,
        disk_breakdown=disk_breakdown,
        region=region,
    ) for s in managed_services]

    usd_inr = fetch_usd_inr_rate() if args.fetch_rate else None

    out_path = build_workbook(project, compute_rows, managed_rows, usd_inr, region=region)
    print(f"Generated (Cyclenerd / GCP calculator pricing): {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="GCP MRR/BOM Excel generator — calculator-verified pricing only"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="Generate Excel from input_bom.json")
    g.add_argument("--input", required=True, help="Path to input JSON")
    g.add_argument("--fetch-rate", action="store_true", help="Add live USD→INR on summary sheet")
    g.add_argument(
        "--pricing",
        default=None,
        help="Path to Cyclenerd pricing.yml (default: data/pricing.yml)",
    )
    g.set_defaults(func=cmd_generate)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
