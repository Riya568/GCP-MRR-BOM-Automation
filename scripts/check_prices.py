import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mrr.pricing_engine import PricingEngine
eng=PricingEngine()
print('n2-custom-2-10240 OD:', eng.instance_monthly('n2-custom-2-10240', cud_3yr=False))
print('n2-custom-2-10240 CUD:', eng.instance_monthly('n2-custom-2-10240', cud_3yr=True))
print('db-standard-2 OD:', eng.instance_monthly('db-standard-2', cud_3yr=False))
print('db-standard-2 CUD:', eng.instance_monthly('db-standard-2', cud_3yr=True))
