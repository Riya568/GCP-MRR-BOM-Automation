import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mrr.pricing_engine import PricingEngine
from mrr.cost_calculator import calculate_server_row
from mrr.managed_service_calculator import calculate_managed_row

REF_SUR = {
    "Disk (SSD)": 61.20,
    "Disk (BPD)": 295.20,
    "Backup": 35.10,
    "Artifact Registry": 9.04,
    "Cloud DNS": 0.80,
    "Cloud Logging": 4.54,
    "Cloud Monitoring": 193.50,
    "Cloud Run": 21.92,
    "Cloud Scheduler": 0.20,
    "Cloud Storage": 7.36,
    "Cloud Armour": 212.75,
    "Load Balancer": 181.30,
    "Secret Manager": 1.20,
    "Networking": 528.38,
    "VM Manager": 24.14,
    "Static IP": 32.85,
    "Fortinet Firewall License": 586.42,
    "Cloud NAT": 9.17,
}

data = json.load(open("input_bom.json", encoding="utf-8-sig"))
engine = PricingEngine(region="asia-south1")
cr = [calculate_server_row(s, engine) for s in data["servers"]]
print(f"Compute TOTAL ours OD={sum(r['total_od'] for r in cr):.2f}  ref=3994.63")
print(f"Compute TOTAL ours 3yr={sum(r['total_cud'] for r in cr):.2f}  ref=2474.74")
print()
managed = list(data["surrounding_services"])
for s in managed:
    r = calculate_managed_row(s, engine)
    ref = REF_SUR.get(s["name"])
    o = float(r["on_demand_usd"])
    if ref is None:
        continue
    diff = o - ref
    mark = "OK" if abs(diff) < 0.5 else "WRONG"
    print(f"{s['name']:28} ours={o:8.2f} ref={ref:8.2f} diff={diff:+7.2f} {mark}")
mr = [calculate_managed_row(s, engine) for s in managed]
print(f"\nSurrounding TOTAL ours={sum(r['on_demand_usd'] for r in mr):.2f}  ref=2205.07")
