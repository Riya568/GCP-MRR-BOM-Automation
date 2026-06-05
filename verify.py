import json
from decimal import Decimal
from mrr.pricing_engine import PricingEngine
from mrr.cost_calculator import calculate_server_row
from mrr.managed_service_calculator import calculate_managed_row
from mrr.machine_catalog import get_specs, is_cloud_sql_machine

with open('input_bom.json') as f:
    data = json.load(f)

engine = PricingEngine(region='asia-south1')
servers = data.get('instances', [])

print("=== COMPUTE ===")
for s in servers:
    r = calculate_server_row(s, engine)
    vcpu, ram = get_specs(s['machine_type'])
    print(f"  {r['name']:20s}  machine={s['machine_type']:25s}  vCPU={vcpu}  RAM={ram}GiB  OD=${float(r['total_od']):.2f}")

print()

total_server_count = sum(int(s.get('quantity',1)) for s in servers)
disk_breakdown = {}
for s in servers:
    qty = int(s.get('quantity',1))
    gb  = float(s.get('storage_gb',0))
    dt  = s.get('disk_type','pd-balanced').lower()
    if gb > 0:
        disk_breakdown[dt] = disk_breakdown.get(dt,0.0) + qty*gb

print(f"Disk breakdown from VMs: {disk_breakdown}")
print(f"Total servers: {total_server_count}")
print()

print("=== SURROUNDING SERVICES ===")
services = data.get('surrounding_services',[])
rows = [calculate_managed_row(s, engine,
    total_server_count=total_server_count,
    total_disk_gb=sum(disk_breakdown.values()),
    disk_breakdown=disk_breakdown, region='asia-south1')
    for s in services]

total = Decimal("0")
for r in rows:
    print(f"  {r['name']:35s}  ${float(r['on_demand_usd']):8.2f}   {r['description'][:50]}")
    total += r['on_demand_usd']
print(f"\n  TOTAL surrounding: ${float(total):.2f}")
