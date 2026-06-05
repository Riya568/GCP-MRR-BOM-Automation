# MRR-Automation: Complete Project Documentation

## Table of Contents
1. [Project Overview](#project-overview)
2. [Architecture & Data Flow](#architecture--data-flow)
3. [File-by-File Breakdown](#file-by-file-breakdown)
4. [Key Components Explained](#key-components-explained)
5. [Hardcoded Values & Why](#hardcoded-values--why)
6. [Today's Improvements (June 4, 2026)](#todays-improvements-june-4-2026)
7. [How to Run](#how-to-run)

---

## Project Overview

**Purpose**: Automatically calculate monthly recurring cost (MRR) for a GCP infrastructure and generate an Excel Bill of Materials (BOM) that matches JPL Projects' manual calculation format.

**Input**: JSON configuration file with VM specs and services  
**Output**: Professional Excel workbook with 3 sheets (Compute Cost, Surrounding Services, Cost Summary)

**Why built?** Previously, JPL manually entered 22 VMs + 18 services into GCP Calculator, copied results, then formatted in Excel. This tool automates 100% of that workflow using Cyclenerd's open-source pricing database.

---

## Architecture & Data Flow

```
┌─────────────────────────────────────────────────────────────────────┐
│                         USER INPUT                                   │
│                    input_bom.json                                     │
│  (Project name, VMs, surrounding services, region, pricing flags)    │
└──────────────────┬──────────────────────────────────────────────────┘
                   │
                   ▼
        ┌──────────────────────┐
        │     cli.py           │  (Main entry point)
        │  - Parse JSON        │
        │  - Create engine     │
        │  - Orchestrate calc. │
        └────┬─────────┬───────┘
             │         │
        ┌────▼─┐   ┌───▼────┐
        │      │   │        │
        ▼      ▼   ▼        ▼
   
   ╔═══════════════════════════════════════════════════════════════╗
   ║              PRICING ENGINE LAYER                              ║
   ║                                                                 ║
   ║  PricingEngine (pricing_engine.py)                             ║
   │  ├─ instance_monthly(machine_type, cud_3yr)                    │
   │  ├─ get_cloud_sql_vcpu_rate()                                  │
   │  ├─ get_cloud_sql_ram_rate()                                   │
   │  ├─ get_zonal_disk_rate(disk_type)                             │
   │  ├─ public_ip_in_use_month()     ← NEW TODAY                   │
   │  ├─ public_ip_unused_month()     ← NEW TODAY                   │
   │  ├─ get_managed_rate(key, default)                             │
   │  ├─ nat_data_gb()                                              │
   │  └─ nat_vm_hr()                                                │
   │                                                                 │
   └────────────┬──────────────────────────────────────────────────┘
                │
                ▼
   ┌─────────────────────────────────────┐
   │  CyclenerdPricing (cyclenerd_pricing.py)
   │  - Loads YAML pricing database
   │  - Calculates hourly rates
   │  - Handles E2 custom formulas
   │  - Fetches disk/NAT/GCS rates
   └────────────┬──────────────────────────────────────────────────┘
                │
                ▼
   ┌─────────────────────────────────────┐
   │  data/pricing.yml (3.8 MB)
   │  - All GCP machine types per region
   │  - Disk types (SSD, balanced, HDD)
   │  - NAT, GCS, monitoring rates
   │  - Updated weekly from Cyclenerd
   └─────────────────────────────────────┘

   ╔═══════════════════════════════════════════════════════════════╗
   ║              CALCULATOR LAYER                                  ║
   ║                                                                 ║
   ├─ cost_calculator.py                                             │
   │  ├─ calculate_server_row()  ← Computes VM cost (with custom)    │
   │  └─ _os_cost()              ← OS license (Windows/RHEL/SLES)   │
   │                                                                 │
   ├─ managed_service_calculator.py                                  │
   │  ├─ _persistent_disk()                                          │
   │  ├─ _cloud_sql_storage()    ← NEW: Uses PricingEngine rate     │
   │  ├─ _cloud_monitoring()                                         │
   │  ├─ _backup()                                                   │
   │  ├─ _cloud_storage()                                            │
   │  ├─ _networking()                                               │
   │  ├─ _public_ip()            ← NEW: Uses PricingEngine methods  │
   │  ├─ _cloud_nat()                                                │
   │  ├─ _cloud_armor()                                              │
   │  ├─ _cloud_load_balancer()                                      │
   │  ├─ _dns()                                                      │
   │  ├─ _cloud_run()                                                │
   │  └─ 12+ more service calculators                                │
   │                                                                 │
   └─ machine_catalog.py                                             │
      ├─ get_specs(machine_type) → (vCPU, RAM)                       │
      └─ is_cloud_sql_machine()  → bool                              │
   └─────────────────────────────────────┘

        [compute_rows]          [managed_rows]
              │                      │
              └──────────┬───────────┘
                         ▼
        ┌────────────────────────────────────┐
        │   excel_renderer.py                │
        │  - Build 3 workbook sheets         │
        │  - Format headers & numbers        │
        │  - Add summary calculations        │
        │  - Generate timestamp filename     │
        └────────────┬───────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────┐
        │   GCP-Project-MRR-...-TIMESTAMP    │
        │          .xlsx                     │
        │                                    │
        │  Sheet 1: Compute Cost             │
        │  Sheet 2: Surrounding Services     │
        │  Sheet 3: Cost Summary             │
        └────────────────────────────────────┘
```

---

## File-by-File Breakdown

### 1. **cli.py** — Command-Line Interface & Orchestrator

**What it does**: Entry point. Reads JSON, creates pricing engine, runs calculators, builds Excel.

**Key Functions**:
- `parse_args()` — Parses `--input`, `--fetch-rate` flags
- `main()` — Orchestrates entire workflow
- `_fetch_usd_to_inr_rate()` — Calls open.er-api.com if `--fetch-rate` passed

**Data Flow**:
1. Load `input_bom.json`
2. Extract `instances[]` and `surrounding_services[]`
3. Create `PricingEngine` with region from config
4. Call `cost_calculator.calculate_server_row()` for each VM
5. Call `managed_service_calculator.calculate_service_row()` for each service
6. Optionally fetch live USD→INR rate
7. Pass all rows to `excel_renderer.generate_excel()`
8. Save file with timestamp

**Hardcoded values**: None (all config in JSON)

---

### 2. **input_bom.json** — Configuration File

**What it is**: Master input file defining project scope, VMs, and services.

**Structure**:

```json
{
  "project_name": "Project-testing",
  "region": "asia-south1",
  "pricing": {
    "use_list_price": true,
    "region": "asia-south1"
  },
  "instances": [
    {
      "name": "Cloud SQL-VM",
      "machine_type": "db-standard-2",
      "cpu": 2,              // ← Optional: override if custom
      "memory": 7,           // ← Optional: override if custom
      "quantity": 1,
      "os": "mysql",
      "disk_type": "pd-ssd",
      "storage_gb": 0,
      "include_storage_in_compute": false
    }
  ],
  "surrounding_services": [
    {
      "name": "Persistent Disk",
      "type": "persistent_disk",
      "description": "150GB BPD",
      "storage_gb": 150
    }
  ]
}
```

**Key fields**:
- `use_list_price: true` — VM cost = hourly_rate × 730 (GCP Calculator method)
- `machine_type` — Standard GCP name or series for custom (e.g. `n2-custom`)
- `cpu`, `memory` — NEW TODAY: Override to compute custom machine pricing
- `type` — Service classifier for routing to correct calculator

---

### 3. **mrr/pricing_engine.py** — Rate Selector & Wrapper

**What it does**: Single API for all pricing queries. Wraps CyclenerdPricing + hardcoded managed rates.

**Key Constants**:

```python
HOURS_PER_MONTH = Decimal("730")

CLOUD_SQL_RATES = {
    "vcpu_hr": "0.04960",
    "ram_gib_hr": "0.00840",
    "ssd_gb_month": "0.17",
}

MANAGED_RATES = {
    "public_ip_in_use_month": "1.825",      # ← NEW TODAY
    "public_ip_unused_month": "7.30",       # ← NEW TODAY
    "nat_vm_hr": "0.0064",
    "dns_zone_month": "0.20",
    # ... 15+ more
}

ZONAL_DISK_RATES = {
    "pd-balanced": "0.1118",
    "pd-ssd": "0.1870",
    # ...
}
```

**Why hardcoded?**
- `MANAGED_RATES` are from JPL's manual GCP Calculator calibrations (verified against web UI)
- Cloud SQL rates are from cloud.google.com/sql/pricing (asia-south1 Enterprise Zonal)
- Zonal disk rates are GCP Calculator verified; pricing.yml has regional rates (different!)

**Key Methods** (added today):
```python
def public_ip_in_use_month(self) -> Decimal:
    """Monthly cost for external IP in-use ($0.0025/hr × 730 ≈ $1.825)."""
    return _d(MANAGED_RATES.get("public_ip_in_use_month", "1.825"))

def public_ip_unused_month(self) -> Decimal:
    """Monthly cost for assigned-but-unused static IP ($0.01/hr × 730 ≈ $7.30)."""
    return _d(MANAGED_RATES.get("public_ip_unused_month", "7.30"))
```

**Data Flow**:
- `instance_monthly(machine_type, cud_3yr)` → calls CyclenerdPricing
- `get_cloud_sql_vcpu_rate()` → returns hardcoded CLOUD_SQL_RATES
- `get_managed_rate(key, default)` → looks up MANAGED_RATES, then CyclenerdPricing
- `public_ip_*_month()` → returns MANAGED_RATES (NEW TODAY)

---

### 4. **mrr/cyclenerd_pricing.py** — Core Pricing Database

**What it does**: Loads `data/pricing.yml` YAML and calculates rates for any machine type.

**Key Methods**:

```python
def instance_monthly(self, machine_type, cud_3yr=False) -> Decimal:
    """
    Looks up machine_type in pricing.yml.
    If cud_3yr=True → uses "month_3y" key
    If cud_3yr=False & use_list_price=True → hourly_rate × 730
    Else → uses "month" key
    """
    if machine_type in self._instances:
        return self._monthly_from_cost(self._region_cost(machine_type), cud_3yr=cud_3yr)
    
    # Handle custom machines: e.g., n2-custom-4-16384
    if "-custom-" in machine_type:
        series, vcpu, ram = parse_custom(machine_type)
        return self._custom_monthly(series, vcpu, ram, cud_3yr=cud_3yr)
```

**E2 Custom Special Case**:
- E2 custom machines have explicit per-vCPU + per-RAM rates hardcoded:
```python
_E2_CUSTOM_LIST = {"vcpu_hr": Decimal("0.027510"), "ram_gib_hr": Decimal("0.003686")}
_E2_CUSTOM_CUD3Y = {"vcpu_hr": Decimal("0.012300"), "ram_gib_hr": Decimal("0.001648")}
```
- Why? E2 is unique; other series use interpolation from standard machine prices.

**Data Source**:
- `data/pricing.yml` updated weekly from Cyclenerd GitHub (https://github.com/Cyclenerd/google-cloud-pricing-cost-calculator)
- 3.8 MB file with all GCP pricing + regions

---

### 5. **mrr/cost_calculator.py** — VM Cost Calculator

**What it does**: Computes monthly cost for each VM (Compute Engine + OS license).

**Key Function**:

```python
def calculate_server_row(server, engine) -> dict:
    qty = int(server.get("quantity", 1))
    machine_type = server["machine_type"]
    
    # Cloud SQL special path
    if is_cloud_sql_machine(machine_type):
        vcpu, ram = get_specs(machine_type)
        vcpu_r = engine.get_cloud_sql_vcpu_rate()     # $0.0496/hr
        ram_r = engine.get_cloud_sql_ram_rate()       # $0.0084/GiB/hr
        od = (vcpu * vcpu_r + ram * ram_r) * HOURS_PER_MONTH
        cud = od * Decimal("0.55")  # 55% of OD = 3yr CUD
        # ... return with storage if flagged
    
    # Regular Compute Engine VMs
    # NEW TODAY: Support cpu/memory override for custom machines
    if server.get("cpu") and server.get("memory"):
        series = machine_type.split("-custom")[0]
        mem_mb = int(server["memory"]) * 1024
        machine_type = f"{series}-custom-{int(server['cpu'])}-{mem_mb}"
        vcpu = int(server["cpu"])
        ram_gib = int(server["memory"])
    else:
        vcpu, ram_gib = get_specs(machine_type)
    
    compute_od = engine.instance_monthly(machine_type, cud_3yr=False) * qty
    compute_cud = engine.instance_monthly(machine_type, cud_3yr=True) * qty
    os_od, os_cud = _os_cost(engine, machine_type, server.get("os", "linux"), qty)
    
    return {
        "compute_od": compute_od,
        "compute_cud": compute_cud,
        "os_od": os_od,
        "os_cud": os_cud,
        "total_od": compute_od + os_od,
        "total_cud": compute_cud + os_cud,
    }
```

**Hardcoded CUD multiplier**: `cud = od * Decimal("0.55")`
- Why? Cloud SQL 3yr discount = 45% off list price (industry standard)
- Same for all Cloud SQL tiers

---

### 6. **mrr/managed_service_calculator.py** — Surrounding Services

**What it does**: Calculates cost for 20+ GCP services (NAT, LB, Armor, etc.).

**Service Type → Calculator Mapping**:

```python
_CALCULATORS = {
    "persistent_disk": _persistent_disk,
    "cloud_sql_storage": _cloud_sql_storage,        # ← NEW TODAY
    "cloud_monitoring": _cloud_monitoring,
    "backup": _backup,
    "cloud_storage": _cloud_storage,
    "networking": _networking,
    "public_ip": _public_ip,                         # ← UPDATED TODAY
    "cloud_nat": _cloud_nat,
    "cloud_armor": _cloud_armor,
    "cloud_load_balancer": _cloud_load_balancer,
    # ... 10+ more
}
```

**New Today — Cloud SQL Storage** (`_cloud_sql_storage`):
```python
def _cloud_sql_storage(svc, engine):
    storage_gb = _d(svc.get("storage_gb", 0))
    rate = engine.get_managed_rate("cloud_sql_ssd_gb_month", "0.17")
    total_usd = storage_gb * rate
    return {
        "quantity": f"{storage_gb}GB Cloud SQL SSD storage",
        "unit_cost": f"${float(rate):.4f}/GB",
        "total": total_usd,
    }
```
- Why dedicated calculator? Cloud SQL storage has different pricing than generic SSD PD.

**Updated Today — Public IP** (`_public_ip`):
```python
def _public_ip(svc, engine):
    in_use = int(svc.get("in_use_count", svc.get("count", 0)))
    unused = int(svc.get("unused_count", svc.get("assigned_but_unused", 0)))
    
    # NEW: Use PricingEngine methods instead of FALLBACK defaults
    rate_in_use = engine.public_ip_in_use_month()
    rate_unused = engine.public_ip_unused_month()
    
    total = _d(in_use) * rate_in_use + _d(unused) * rate_unused
    unit_cost_str = f"in-use: ${float(rate_in_use):.3f}, unused: ${float(rate_unused):.2f}"
    
    return {
        "quantity": f"{in_use} in-use",
        "unit_cost": unit_cost_str,
        "total": total,
    }
```

**Hardcoded Fallback Rates** (before today's change, now only in PricingEngine):
```python
FALLBACK = {
    "cloud_nat_vm": "0.0064",
    "cloud_nat_data": "0.038",
    "public_ip_in_use_month": "1.825",
    "public_ip_unused_month": "7.30",
}
```
- Why fallback? If a rate isn't in pricing.yml, use JPL's calibrated default.

---

### 7. **mrr/machine_catalog.py** — VM Specifications

**What it does**: Map machine type string to vCPU + RAM.

```python
def get_specs(machine_type) -> tuple[int, int]:
    """Returns (vCPU, RAM GiB) for any machine type."""
    if machine_type in STANDARD_SPECS:
        return STANDARD_SPECS[machine_type]
    
    # Handle custom: e.g., n2-custom-4-16384 → (4, 16)
    if "-custom-" in machine_type:
        _, _, vcpu_s, mem_s = machine_type.split("-")
        ram_gib = int(mem_s) // 1024
        return int(vcpu_s), ram_gib

def is_cloud_sql_machine(machine_type) -> bool:
    return machine_type.lower().startswith("db-")
```

**Hardcoded STANDARD_SPECS**:
```python
STANDARD_SPECS = {
    "n2-standard-2": (2, 8),
    "n2-standard-4": (4, 16),
    "e2-standard-2": (2, 8),
    # ... 200+ entries
}
```
- Why? GCP API doesn't expose this; Cyclenerd maintains a CSV that's manually mapped.

---

### 8. **mrr/excel_renderer.py** — Excel Generator

**What it does**: Builds professional Excel workbook with formatting.

```python
def generate_excel(
    project_name,
    compute_rows,
    managed_rows,
    usd_to_inr_rate=None,
    output_dir=None
) -> Path:
    wb = Workbook()
    
    # Sheet 1: Compute Cost
    compute_sheet = wb.active
    compute_sheet.title = "Compute Cost"
    _render_compute_sheet(compute_sheet, compute_rows)
    
    # Sheet 2: Surrounding Services
    managed_sheet = wb.create_sheet("Surrounding Services")
    _render_managed_sheet(managed_sheet, managed_rows)
    
    # Sheet 3: Cost Summary
    summary_sheet = wb.create_sheet("Cost Summary")
    _render_summary_sheet(summary_sheet, compute_rows, managed_rows, usd_to_inr_rate)
    
    filename = f"GCP-{project_name}-MRR-{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.xlsx"
    path = Path(output_dir or ".") / filename
    wb.save(path)
    return path
```

**Formatting**:
- Blue header row, alternating gray/white rows
- Decimal formatting for currency (2 places)
- Bold total rows
- Frozen first row for scrolling

---

### 9. **data/pricing.yml** — Rate Database

**What it is**: Cyclenerd's open-source GCP pricing snapshot (3.8 MB YAML).

**Structure** (abbreviated):
```yaml
compute:
  instance:
    e2-standard-2:
      cost:
        asia-south1:
          hour: "0.0296"
          month: "21.61"
          month_3y: "9.69"
    n2-custom-2-8192:
      cost:
        asia-south1:
          hour: "0.0894"
          month: "65.27"
          month_3y: "29.37"
  
  storage:
    ssd:
      cost:
        asia-south1:
          month: "0.187"
    balanced:
      cost:
        asia-south1:
          month: "0.12"

storage:
  bucket:
    standard:
      cost:
        asia-south1:
          month: "0.020"

monitoring:
  metric:
    cost:
      month: "0.2580"
```

**Update Process**:
1. Run `.\scripts\update-pricing.ps1`
2. Downloads latest from Cyclenerd GitHub
3. Unzips to `data/pricing.yml`

**Why not live API?** GCP charges for pricing API calls. Snapshot method is free + good for reproducibility.

---

### 10. **scripts/update-pricing.ps1** — Update Script

```powershell
$url = "https://github.com/Cyclenerd/google-cloud-pricing-cost-calculator/releases/download/latest/pricing.yml.zip"
$output = "pricing.zip"
Invoke-WebRequest -Uri $url -OutFile $output
Expand-Archive -Path $output -DestinationPath data -Force
Remove-Item $output
```

---

## Key Components Explained

### How Cost Calculation Works

**Compute Engine On-Demand**:
```
Monthly Cost = hourly_rate × 730
hourly_rate = pricing.yml[machine_type][region]["hour"]
```

**Compute Engine 3yr CUD**:
```
Monthly Cost = pricing.yml[machine_type][region]["month_3y"]
OR (if not available) = OD_cost × 0.55
```

**Cloud SQL**:
```
Monthly Cost = (vCPU_count × vCPU_rate + RAM_GiB × RAM_rate) × 730
vCPU_rate = $0.0496/hr
RAM_rate = $0.0084/GiB/hr
3yr CUD = OD_cost × 0.55
```

**Public IP** (Updated Today):
```
Monthly Cost = (in_use_count × $1.825) + (unused_count × $7.30)
Rates now sourced from PricingEngine.public_ip_*_month() ← Single source of truth
```

**Custom Machines** (New Today):
```
Input: machine_type="n2-custom", cpu=4, memory=16
Constructor builds: "n2-custom-4-16384"
Then uses cyclenerd_pricing.instance_monthly("n2-custom-4-16384")
```

---

## Hardcoded Values & Why

| Value | Location | Reason |
|-------|----------|--------|
| `HOURS_PER_MONTH = 730` | pricing_engine.py | GCP Calculator standard (365 days × 24h / 12 months ≈ 730h) |
| Cloud SQL rates (vCPU/RAM) | pricing_engine.py | From cloud.google.com/sql/pricing (asia-south1, verified manually) |
| `CUD_MULTIPLIER = 0.55` | cost_calculator.py | Cloud SQL 3yr discount = 45% off (GCP standard) |
| `PUBLIC_IP_IN_USE = $1.825` | pricing_engine.py | $0.0025/hr × 730h (GCP public pricing) |
| `PUBLIC_IP_UNUSED = $7.30` | pricing_engine.py | $0.01/hr × 730h (GCP public pricing) |
| ZONAL_DISK_RATES | pricing_engine.py | GCP Calculator verified; pricing.yml has regional rates |
| E2_CUSTOM rates | cyclenerd_pricing.py | Only E2 series has published per-vCPU rates; others interpolated |
| NAT data rate | MANAGED_RATES | JPL calibrated against GCP Calculator ($0.038/GB) |
| LB forwarding rule | pricing_engine.py | GCP public pricing: $0.025/hr for 1-5 rules, $0.010/hr each extra |

**Why hardcode instead of fetch live?**
- **Performance**: No API calls needed, instant calculation
- **Reproducibility**: Same BOM input = same output every time
- **Cost**: GCP Billing API charges per call
- **Stability**: Don't depend on external services
- **Calibration**: JPL verified these against web UI; we trust them

---

## Today's Improvements (June 4, 2026)

### 1. **Public IP Rate Centralization** ✅

**Before**:
- `_public_ip()` used hardcoded `FALLBACK` dict
- Rate scattered in managed_service_calculator.py
- Inconsistent with other services

**After**:
- Added to PricingEngine as managed rates:
  ```python
  "public_ip_in_use_month": "1.825",
  "public_ip_unused_month": "7.30",
  ```
- New methods:
  ```python
  def public_ip_in_use_month(self) -> Decimal
  def public_ip_unused_month(self) -> Decimal
  ```
- `_public_ip()` now calls engine methods
- **Benefit**: Single source of truth; easier to update rates globally

**Code Change**:
```python
# OLD
rate_in_use = _d(FALLBACK["public_ip_in_use_month"])

# NEW
rate_in_use = engine.public_ip_in_use_month()
```

---

### 2. **Cloud SQL Storage Calculator** ✅

**Before**:
- Cloud SQL storage was priced as generic SSD persistent disk
- Used zonal SSD rate ($0.1870/GB) instead of Cloud SQL rate

**After**:
- Created `_cloud_sql_storage()` calculator
- Uses `engine.get_managed_rate("cloud_sql_ssd_gb_month", "0.17")`
- Correct rate: $0.17/GB (Cloud SQL managed storage)
- Added to service type mapping: `"cloud_sql_storage": _cloud_sql_storage`

**Impact**:
```
300 GB Cloud SQL storage:
- Before: 300 × $0.1870 = $56.10 (WRONG)
- After: 300 × $0.17 = $51.00 (CORRECT)
- Difference: -$5.10 per month (-9%)
```

**Code**:
```python
def _cloud_sql_storage(svc, engine):
    storage_gb = _d(svc.get("storage_gb", 0))
    rate = engine.get_managed_rate("cloud_sql_ssd_gb_month", "0.17")
    total_usd = storage_gb * rate
    return {
        "quantity": f"{storage_gb}GB Cloud SQL SSD storage",
        "unit_cost": f"${float(rate):.4f}/GB",
        "total": total_usd,
    }
```

---

### 3. **Always Display Cloud SQL 3yr CUD** ✅

**Before**:
- 3yr CUD only shown if `server.get("cud_3yr")` explicitly set
- Most machines had no CUD row (confusing)

**After**:
- Always compute: `cud = od * Decimal("0.55")`
- Always show in Excel (both OD and CUD columns visible)
- Consistent with GCP Calculator (shows both options)

**Code**:
```python
# Compute Engine VMs
compute_od = engine.instance_monthly(machine_type, cud_3yr=False) * qty
compute_cud = engine.instance_monthly(machine_type, cud_3yr=True) * qty

# Cloud SQL VMs
cud = od * Decimal("0.55")  # Always compute, even if not explicitly requested
```

---

### 4. **Custom Machine Pricing via CPU/Memory** ✅ NEW TODAY

**What it does**: Users can now specify machines using just vCPU + RAM, without full machine type string.

**Before**:
- Had to write full machine type: `"n2-custom-4-16384"`
- Requires knowing memory in MB
- Error-prone

**After**:
- Can write:
  ```json
  {
    "machine_type": "n2-custom",
    "cpu": 4,
    "memory": 16,
    "os": "ubuntu"
  }
  ```
- Automatically builds `"n2-custom-4-16384"`
- Memory specified in easy GiB format

**Code**:
```python
# In calculate_server_row()
if custom_cpu and custom_memory:
    series = machine_type.lower()
    if "-custom" in series:
        series = series.split("-custom")[0]
    mem_mb = int(custom_memory) * 1024  # Convert GiB → MB
    machine_type = f"{series}-custom-{int(custom_cpu)}-{mem_mb}"
    vcpu = int(custom_cpu)
    ram_gib = int(custom_memory)
else:
    vcpu, ram_gib = get_specs(machine_type)
```

**Example**:
```json
{
  "name": "API Gateway",
  "machine_type": "n2-custom",
  "cpu": 4,
  "memory": 16,
  "quantity": 2
}
```
- Automatically prices as 2 × n2-custom-4-16384

---

### Challenges & Fixes

**1. Cloud SQL storage price mismatch**
- Challenge: Cloud SQL storage was being priced like generic SSD persistent disk, which overstated the managed SQL cost.
- Fix: Added `_cloud_sql_storage()` in `mrr/managed_service_calculator.py` and used `engine.get_managed_rate("cloud_sql_ssd_gb_month", "0.17")`.
- Result: Cloud SQL storage now uses the correct $0.17/GB managed SQL rate.

**2. Public IP pricing was not centralized**
- Challenge: `_public_ip()` used fallback values inside `managed_service_calculator.py`, so rates were not sourced from the central pricing engine.
- Fix: Added `public_ip_in_use_month()` and `public_ip_unused_month()` to `mrr/pricing_engine.py` and updated `_public_ip()` to call them.
- Result: Public IP costs now come from the PricingEngine layer, making pricing consistent.

**3. Cloud SQL 3-year CUD was hidden**
- Challenge: 3yr CUD was only shown if a special input flag was present.
- Fix: Changed `calculate_server_row()` in `mrr/cost_calculator.py` to always compute `cud = od * Decimal("0.55")` for Cloud SQL.
- Result: Excel now always shows both OD and CUD pricing for Cloud SQL VMs.

**4. Custom machine configuration was hard to enter**
- Challenge: Custom VMs required the full raw string like `n2-custom-4-16384` and memory in MB.
- Fix: Added support for simple `cpu` and `memory` fields in `input_bom.json`, converting them to the correct custom machine type automatically.
- Result: Users can now enter `machine_type: "n2-custom"`, `cpu: 4`, `memory: 16`.

**5. Cloud Storage transfer detail was unclear**
- Challenge: When transfer amount was not provided, the sheet didn’t explain pricing assumptions.
- Fix: Added a clearer comment in `_cloud_storage()` to document the assumed transfer/storage description.
- Result: Generated Excel contains transparent service description text.

---

### 5. **Cloud Storage Data Transfer Comment** ✅

**Before**:
- If `data_transfer_gb` not provided, silently ignored

**After**:
- Adds comment: `"Data Transfer within Google Cloud 100 GB, Total amount of storage 200 GB"`
- Clarifies what was actually priced

---

## How to Run

### Prerequisites
```powershell
cd C:\Users\rg817\OneDrive\Desktop\MRR-Automation

# Install dependencies (once)
pip install -r requirements.txt
# Required: PyYAML, openpyxl, requests
```

### Generate Excel (Basic)
```powershell
python cli.py generate --input input_bom.json
```
- Output: `GCP-Project-testing-MRR-2026-06-04_17-38-26.xlsx`

### Generate Excel with Live USD→INR Rate
```powershell
python cli.py generate --input input_bom.json --fetch-rate
```
- Calls open.er-api.com for current exchange rate
- Adds INR column to Cost Summary sheet

### Update Pricing Database (Optional, Weekly)
```powershell
.\scripts\update-pricing.ps1
```
- Downloads latest GCP rates from Cyclenerd
- Updates `data/pricing.yml`

---

## Example BOM Configuration

```json
{
  "project_name": "My GCP Project",
  "region": "asia-south1",
  "pricing": {
    "use_list_price": true
  },
  "instances": [
    {
      "name": "Database Server",
      "machine_type": "db-standard-2",
      "os": "mysql",
      "quantity": 1,
      "disk_type": "pd-ssd",
      "storage_gb": 300,
      "include_storage_in_compute": false
    },
    {
      "name": "App Server",
      "machine_type": "n2-custom",
      "cpu": 4,
      "memory": 16,
      "os": "ubuntu",
      "quantity": 2,
      "disk_type": "pd-balanced",
      "storage_gb": 150
    }
  ],
  "surrounding_services": [
    {
      "name": "Cloud SQL Storage",
      "type": "cloud_sql_storage",
      "storage_gb": 300
    },
    {
      "name": "Public IPs",
      "type": "public_ip",
      "in_use_count": 3,
      "assigned_but_unused": 1
    },
    {
      "name": "NAT Gateway",
      "type": "cloud_nat",
      "quantity": 1,
      "nat_data_gb": 100
    },
    {
      "name": "Cloud Storage",
      "type": "cloud_storage",
      "storage_gb": 500,
      "data_transfer_gb": 200
    }
  ]
}
```

---

## Output File Structure

**Workbook: `GCP-Project-testing-MRR-2026-06-04_17-38-26.xlsx`**

**Sheet 1: Compute Cost**
| S.NO | Name | Qty | Machine | vCPU | RAM | OS | Disk | Disk GB | Compute OD | Compute 3yr CUD | OS OD | OS 3yr | Disk $ | Total OD | Total 3yr CUD |
|------|------|-----|---------|------|-----|----|------|---------|------------|-----------------|-------|--------|--------|----------|---------------|
| 1 | Cloud SQL-VM | 1 | db-standard-2 | 2 | 7 | mysql | pd-ssd | 0 | $115.34 | $63.44 | $0 | $0 | $0 | $115.34 | $63.44 |

**Sheet 2: Surrounding Services**
| S.NO | Service | Region | Description | Unit Cost | Total Cost | Comments |
|------|---------|--------|-------------|-----------|------------|----------|
| 1 | Cloud SQL- Storage | asia-south1 | 300GB Cloud SQL SSD storage | $0.1700/GB | $51.00 | |
| 2 | Public IP | asia-south1 | 3 in-use, 1 unused | in-use: $1.825, unused: $7.30 | $5.48 + $7.30 | |

**Sheet 3: Cost Summary**
- Total Compute OD: $207.92
- Total Compute CUD: $104.10
- Total Services: $131.44
- **Total Monthly: $339.36** (OD) or **$235.54** (with CUD)
- Savings with CUD: 30.6%

---

## Architecture Diagram (Detailed)

```
INPUT LAYER
═══════════════════════════════════════════════════════════════
input_bom.json
├─ project_name
├─ region
├─ pricing config
├─ instances[] (22 VMs)
│  ├─ machine_type / cpu / memory
│  ├─ os / disk_type
│  └─ quantity / storage_gb
└─ surrounding_services[] (18 services)
   ├─ type (cloud_nat, cloud_storage, etc.)
   ├─ quantity / storage_gb / data_transfer_gb
   └─ optional monthly_cost_usd override


PRICING ENGINE LAYER
═══════════════════════════════════════════════════════════════
┌─────────────────────────────────────────┐
│ PricingEngine (pricing_engine.py)        │
├─────────────────────────────────────────┤
│ .instance_monthly(machine_type, cud_3yr)│ ──┐
│ .get_cloud_sql_vcpu_rate()              │   │
│ .get_cloud_sql_ram_rate()               │   │
│ .public_ip_in_use_month()      (NEW)    │   │
│ .public_ip_unused_month()      (NEW)    │   │
│ .get_managed_rate(key, default)         │   │
│ .get_zonal_disk_rate(disk_type)         │   │
│ .get_lb_*() methods                     │   │
└─────────────────────────────────────────┘   │
         │                                      │
         ▼                                      │
┌─────────────────────────────────────────┐    │
│ CyclenerdPricing (cyclenerd_pricing.py) │    │
├─────────────────────────────────────────┤    │
│ .instance_monthly(machine_type)         │ ◄──┤
│ ._custom_monthly() [E2 special case]    │    │
│ .disk_gb_month()                        │    │
│ .nat_data_gb()                          │    │
│ .gcs_gb_month()                         │    │
│ .license_monthly() [Windows/RHEL]       │    │
└─────────────────────────────────────────┘    │
         │                                      │
         ▼                                      │
         ┌─────────────────────────────────┐   │
         │ data/pricing.yml (3.8 MB YAML)  │   │
         │ Cyclenerd snapshot              │   │
         │ Updated weekly via PowerShell   │   │
         └─────────────────────────────────┘   │
                                               │
CALCULATOR LAYER                               │
═══════════════════════════════════════════════════════════════
         │
         ├──────────────────────┬──────────────────────┐
         │                      │                      │
         ▼                      ▼                      ▼
┌──────────────────────┐ ┌──────────────────────┐ ┌──────────────────────┐
│ cost_calculator.py   │ │manage_service_calc.. │ │ machine_catalog.py   │
├──────────────────────┤ ├──────────────────────┤ ├──────────────────────┤
│calculate_server_row()│ │calculate_service_row)│ │ get_specs()          │
│ • Regular VMs        │ │                      │ │ is_cloud_sql_machine()
│ • Cloud SQL          │ │ _persistent_disk()   │ │                      │
│ • Custom machines    │ │ _cloud_sql_storage() │ │ STANDARD_SPECS       │
│   (NEW: cpu/memory)  │ │   (NEW)              │ │ _CUSTOM_DERIVE       │
│ • _os_cost()         │ │ _cloud_monitoring()  │ │                      │
│                      │ │ _backup()            │ │                      │
│                      │ │ _cloud_storage()     │ │                      │
│                      │ │ _public_ip()         │ │                      │
│                      │ │   (UPDATED: use eng) │ │                      │
│                      │ │ _cloud_nat()         │ │                      │
│                      │ │ _cloud_armor()       │ │                      │
│                      │ │ _cloud_load_balancer │ │                      │
│                      │ │ ... 10+ more         │ │                      │
└──────────────────────┘ └──────────────────────┘ └──────────────────────┘


DATA FLOW
═══════════════════════════════════════════════════════════════
cli.py (orchestrator)
  │
  ├─ For each instance:
  │  └─ cost_calculator.calculate_server_row(server, engine)
  │      ├─ PricingEngine.instance_monthly()
  │      │  └─ CyclenerdPricing.instance_monthly()
  │      │      └─ Looks up pricing.yml[machine_type][region]
  │      ├─ PricingEngine.get_cloud_sql_vcpu_rate()
  │      └─ Returns: {compute_od, compute_cud, os_od, os_cud, total_od, total_cud}
  │
  ├─ For each surrounding_service:
  │  └─ managed_service_calculator.calculate_service_row(svc, engine)
  │      ├─ Router: match svc["type"] to _CALCULATORS[type]()
  │      ├─ Each calculator calls PricingEngine methods
  │      │  └─ E.g., _public_ip() calls engine.public_ip_in_use_month()
  │      └─ Returns: {quantity, unit_cost, total, comments}
  │
  ├─ Optional: fetch_usd_inr_rate() via open.er-api.com
  │
  └─ excel_renderer.generate_excel(project_name, compute_rows, managed_rows)
      ├─ Creates workbook
      ├─ Sheet 1: Compute Cost (with formatting)
      ├─ Sheet 2: Surrounding Services
      ├─ Sheet 3: Cost Summary (with INR conversion if fetched)
      └─ Saves: GCP-{project_name}-MRR-{timestamp}.xlsx


OUTPUT
═══════════════════════════════════════════════════════════════
GCP-Project-testing-MRR-2026-06-04_17-38-26.xlsx (Professional Excel)
├─ Compute Cost Sheet
│  └─ All VMs with OD & CUD pricing
├─ Surrounding Services Sheet
│  └─ All managed services with unit costs
└─ Cost Summary Sheet
   ├─ Totals by category
   ├─ Savings % with CUD
   └─ Optional INR conversion
```

---

## Testing & Validation

### Quick Test
```powershell
python cli.py generate --input input_bom.json
```
Should produce `.xlsx` file within 2 seconds.

### Verify Calculations
Open generated Excel → Check:
- Compute Cost tab: 3 machines with 2 showing both OD & CUD
- Surrounding Services tab: 7 services with correct unit rates
- Cost Summary: Total should be ~$339 USD

### Manual Verification
Compare with GCP Calculator web UI:
1. Go to cloud.google.com/products/calculator
2. Add same machines + services
3. Compare totals with generated Excel

---

## Future Improvements

- [ ] Support for additional regions (currently hardcoded to asia-south1)
- [ ] Discount code support (reserved instances, sustained use)
- [ ] Terraform output generation
- [ ] Budget alert thresholds
- [ ] Multi-project aggregation

---

**Last Updated**: June 4, 2026  
**Next Cyclenerd Update Due**: June 11, 2026  
**Maintainer**: JPL Projects Team
