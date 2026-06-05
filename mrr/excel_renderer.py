"""Excel workbook generation for Compute, Surrounding Services, and Summary."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def _currency(v: Decimal) -> float:
    return float(v.quantize(Decimal("0.01")))


def _inr(usd: Decimal, rate: Decimal | None) -> str:
    if rate is None:
        return ""
    return f"INR{(usd * rate).quantize(Decimal('0.00')):,.2f}"


def _safe_filename_part(name: str) -> str:
    """Strip characters invalid on Windows file names."""
    cleaned = re.sub(r'[<>:"/\\|?*]', "-", name.strip())
    return re.sub(r"\s+", " ", cleaned) or "Project"


# Colors
DARK_BLUE   = "1F3864"
MED_BLUE    = "2E75B6"
LIGHT_BLUE  = "BDD7EE"
HEADER_BLUE = "1F3864"
GRAY        = "F2F2F2"
GREEN       = "C6EFCE"
YELLOW      = "FFFF00"
WHITE       = "FFFFFF"


def _thin_border() -> Border:
    s = Side(border_style="thin", color="000000")
    return Border(top=s, left=s, right=s, bottom=s)


def _apply_border(ws, min_row, max_row, min_col, max_col):
    for r in range(min_row, max_row + 1):
        for c in range(min_col, max_col + 1):
            ws.cell(row=r, column=c).border = _thin_border()


def build_workbook(
    project_name: str,
    compute_rows: Iterable[dict[str, Any]],
    managed_rows: Iterable[dict[str, Any]],
    usd_inr_rate: Decimal | None = None,
    region: str = "asia-south1",
) -> Path:
    compute_rows = list(compute_rows)
    managed_rows = list(managed_rows)
    data_region  = region

    wb = Workbook()
    ws_compute = wb.active
    ws_compute.title = "Compute Cost"
    ws_sur = wb.create_sheet("Surrounding Services")
    ws_sum = wb.create_sheet("Cost Summary")

    # ── Tab 1: Compute Cost ──────────────────────────────────────────────────
    _style_header(ws_compute, [
        "Name", "Qty", "Machine", "vCPU", "RAM (GiB)", "OS", "Disk", "Disk GB",
        "Compute On-Demand $", "Compute 3yr CUD $",
        "OS On-Demand $", "OS 3yr CUD $",
        "Disk $", "Total On-Demand $", "Total 3yr CUD $",
    ])
    row_idx = 2
    total_compute_od  = Decimal("0")
    total_compute_cud = Decimal("0")
    for row in compute_rows:
        ws_compute.append([
            row["name"],
            row["quantity"],
            row["machine_type"],
            row["vcpu"],
            row["ram_gib"],
            row["os"],
            row["disk_type"],
            float(row["storage_gb"]),
            _currency(row["compute_od"]),
            _currency(row["compute_cud"]),
            _currency(row["os_od"]),
            _currency(row["os_cud"]),
            _currency(row["disk_cost"]),
            _currency(row["total_od"]),
            _currency(row["total_cud"]),
        ])
        if row_idx % 2 == 0:
            _shade_row(ws_compute, row_idx, GRAY)
        total_compute_od  += row["total_od"]
        total_compute_cud += row["total_cud"]
        row_idx += 1

    _add_total_row(ws_compute, row_idx, "TOTAL", total_compute_od, total_compute_cud)
    _autofit(ws_compute)

    # ── Tab 2: Surrounding Services (screenshot format) ─────────────────────
    total_sur_od, total_sur_cud = _build_surrounding_tab(ws_sur, managed_rows, region=data_region)
    _autofit(ws_sur)
    # Fix description column wider
    ws_sur.column_dimensions["E"].width = 45
    ws_sur.column_dimensions["F"].width = 16
    ws_sur.column_dimensions["G"].width = 16

    # ── Tab 3: Cost Summary (screenshot layout) ──────────────────────────────
    _build_cost_summary(
        ws_sum,
        total_compute_od, total_compute_cud,
        total_sur_od, total_sur_cud,
        usd_inr_rate,
    )
    _autofit(ws_sum)

    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    safe_project = _safe_filename_part(project_name)
    out_name = f"GCP-{safe_project}-MRR-{stamp}.xlsx"
    out_path = Path(out_name).resolve()
    wb.save(out_path)
    return out_path


def _build_cost_summary(
    ws,
    compute_od: Decimal, compute_cud: Decimal,
    sur_od: Decimal, sur_cud: Decimal,
    rate: Decimal | None,
) -> None:
    """
    Build Cost Summary matching the screenshot layout:

    Left block (On-Demand):                Right block (3yr CUD):
    S.No | Description | Cost USD | INR    S.No | Description | Cost USD | INR
    INR1 | Compute     | $xxx     | INRxx  INR1 | Compute     | $xxx     | INRxx
    INR2 | Surrounding | $xxx     | INRxx  INR2 | Surrounding | $xxx     | INRxx
         | Total Monthly| $xxx    | INRxx       | Total Monthly| $xxx    | INRxx
         | Total Annual | $xxx    | INRxx       | Total Annual | $xxx    | INRxx
    """

    grand_od  = compute_od  + sur_od
    grand_cud = compute_cud + sur_cud

    INR_RATE_DISPLAY = float(rate) if rate else 84.0   # default display rate

    def usd_str(v: Decimal) -> str:
        return f"${_currency(v):,.2f}"

    def inr_str(v: Decimal) -> str:
        r = rate if rate else Decimal("84")
        return f"INR{float((v * r).quantize(Decimal('0.01'))):,.2f}"

    # ── Row 1: blank ────────────────────────────────────────────────────────
    # ── Row 2: Section title ─────────────────────────────────────────────────
    ws.append([])  # row 1 empty

    # Helper to write a 4-col block starting at given column
    def write_block(start_row: int, start_col: int, compute: Decimal, sur: Decimal, grand: Decimal, label: str):
        """Write one summary block (On-Demand OR 3yr CUD)."""
        r = start_row
        c = start_col

        # Header row
        _write_cell(ws, r, c,   "S.No",        bold=True, bg=MED_BLUE, fg=WHITE, align="center")
        _write_cell(ws, r, c+1, "Description", bold=True, bg=MED_BLUE, fg=WHITE, align="center")
        _write_cell(ws, r, c+2, f"Cost (USD $/per month)",  bold=True, bg=MED_BLUE, fg=WHITE, align="center")
        _write_cell(ws, r, c+3, f"Cost (INR ₹/per month)", bold=True, bg=MED_BLUE, fg=WHITE, align="center")

        # INR1 — Compute Cost
        _write_cell(ws, r+1, c,   "INR1",          bg=LIGHT_BLUE, align="center")
        _write_cell(ws, r+1, c+1, "Compute Cost",  bg=LIGHT_BLUE)
        _write_cell(ws, r+1, c+2, usd_str(compute), bg=LIGHT_BLUE, align="right")
        _write_cell(ws, r+1, c+3, inr_str(compute), bg=LIGHT_BLUE, align="right")

        # INR2 — Surrounding Services
        _write_cell(ws, r+2, c,   "INR2",                  bg=LIGHT_BLUE, align="center")
        _write_cell(ws, r+2, c+1, "Other surrounding services", bg=LIGHT_BLUE)
        _write_cell(ws, r+2, c+2, usd_str(sur),   bg=LIGHT_BLUE, align="right")
        _write_cell(ws, r+2, c+3, inr_str(sur),   bg=LIGHT_BLUE, align="right")

        # Empty row between data and totals
        r_total = r + 4

        # Total Monthly
        _write_cell(ws, r_total,   c,   "",                  bg=LIGHT_BLUE)
        _write_cell(ws, r_total,   c+1, "Total Monthly Cost", bold=True, bg=LIGHT_BLUE)
        _write_cell(ws, r_total,   c+2, usd_str(grand),       bold=True, bg=LIGHT_BLUE, align="right")
        _write_cell(ws, r_total,   c+3, inr_str(grand),       bold=True, bg=LIGHT_BLUE, align="right")

        # Total Annual
        _write_cell(ws, r_total+1, c,   "",                  bg=LIGHT_BLUE)
        _write_cell(ws, r_total+1, c+1, "Total Annual Cost",  bold=True, bg=LIGHT_BLUE)
        _write_cell(ws, r_total+1, c+2, usd_str(grand * 12),  bold=True, bg=LIGHT_BLUE, align="right")
        _write_cell(ws, r_total+1, c+3, inr_str(grand * 12),  bold=True, bg=LIGHT_BLUE, align="right")

        # Borders around full block
        _apply_border(ws, r, r_total+1, c, c+3)

    # Left block: On-Demand — starts at row 2, col 2 (B)
    write_block(2, 2, compute_od, sur_od, grand_od, "On-Demand")

    # Gap column (col 6 = F is empty)

    # Right block: 3yr CUD — starts at row 2, col 7 (G)
    write_block(2, 7, compute_cud, sur_cud, grand_cud, "3yr CUD")

    # Note at bottom
    note_row = 11
    ws.cell(row=note_row, column=2).value = "Please note:"
    ws.cell(row=note_row, column=2).font = Font(bold=True)

    notes = [
        "Billing will be monthly based only on actual consumption and the estimates are exclusive of taxes and duties.",
        f"USD INR conversion considered for this proposal is {INR_RATE_DISPLAY:.0f}. Actual conversion at the time of invoicing will be applicable.",
        "Managed services costs will be charged as per the predefined rates by the service provider.",
        "Implementation costs will be shared after understanding and finalization of the scope.",
        "Prices mentioned are subject to final commit number agreement and management approvals at Google.",
        "In this BOQ, we have not considered the pricing of APIs and models.",
    ]
    for i, note in enumerate(notes):
        ws.cell(row=note_row + 1 + i, column=2).value = note
        ws.cell(row=note_row + 1 + i, column=2).font = Font(size=9)

    audit_row = note_row + 1 + len(notes)
    ws.cell(row=audit_row, column=2).value = (
        "Rate Audit Reference: Prices are sourced from GCP Pricing Calculator and Cyclenerd pricing.yml."
    )
    ws.cell(row=audit_row, column=2).font = Font(italic=True, size=9)

    # Set column widths manually for summary sheet
    col_widths = {
        "A": 4, "B": 14, "C": 22, "D": 24,
        "E": 4,                             # gap
        "F": 4, "G": 14, "H": 22, "I": 24,
    }
    for col_letter, width in col_widths.items():
        ws.column_dimensions[col_letter].width = width


def _write_cell(ws, row: int, col: int, value, *, bold=False, bg=None, fg="000000", align="left"):
    cell = ws.cell(row=row, column=col, value=value)
    cell.font = Font(bold=bold, color=fg)
    if bg:
        cell.fill = PatternFill("solid", fgColor=bg)
    cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=True)


def _style_header(ws, titles):
    ws.append(titles)
    for cell in ws[1]:
        cell.font = Font(bold=True, color=WHITE)
        cell.fill = PatternFill("solid", fgColor=HEADER_BLUE)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _thin_border()


def _shade_row(ws, row_idx: int, color: str):
    for cell in ws[row_idx]:
        cell.fill = PatternFill("solid", fgColor=color)


def _add_total_row(ws, row_idx: int, label: str, od: Decimal, cud: Decimal):
    # Fill blanks up to last two columns
    blanks = [""] * (ws.max_column - 3) if ws.max_column > 3 else []
    ws.append([label] + blanks + [_currency(od), _currency(cud)])
    for cell in ws[row_idx]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor=LIGHT_BLUE)


def _autofit(ws):
    for col in ws.columns:
        max_len = 0
        try:
            col_letter = col[0].column_letter
        except AttributeError:
            continue   # skip merged cell columns
        for cell in col:
            try:
                if cell.value is not None:
                    max_len = max(max_len, len(str(cell.value)))
            except Exception:
                pass
        ws.column_dimensions[col_letter].width = min(max_len + 3, 40)


def _build_surrounding_tab(
    ws,
    managed_rows: list[dict[str, Any]],
    region: str = "asia-south1",
) -> tuple[Decimal, Decimal]:
    """
    Build Surrounding Services sheet matching screenshot:
    Merged title row → Header row (S.NO, Service, Region, Description,
    Unit Cost($), Total Cost($), Comments) → data rows → TOTAL row.
    Returns (total_od, total_cud).
    """
    from openpyxl.utils import get_column_letter

    COLS = 7   # A..G

    # ── Row 1: Merged title "Surrounding services" ───────────────────────────
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=COLS)
    title_cell = ws.cell(row=1, column=1, value="Surrounding services")
    title_cell.font      = Font(bold=True, color=WHITE, size=12)
    title_cell.fill      = PatternFill("solid", fgColor=MED_BLUE)
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 20

    # ── Row 2: Column headers ────────────────────────────────────────────────
    headers = ["S.NO", "Service", "Region", "Description",
               "Unit Cost($)", "Total Cost ($)", "Comments"]
    for ci, h in enumerate(headers, start=1):
        c = ws.cell(row=2, column=ci, value=h)
        c.font      = Font(bold=True, color=WHITE)
        c.fill      = PatternFill("solid", fgColor=MED_BLUE)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border    = _thin_border()
    ws.row_dimensions[2].height = 22

    # ── Data rows ────────────────────────────────────────────────────────────
    total_od  = Decimal("0")
    total_cud = Decimal("0")
    row_idx   = 3

    for sno, row in enumerate(managed_rows, start=1):
        od  = row["on_demand_usd"]
        cud = row["cud_3yr_usd"]
        total_od  += od
        total_cud += cud

        # Determine region display
        stype = row.get("type", "")
        if stype in ("cloud_load_balancing", "load_balancer", "cloud_armor"):
            region_display = "Global"
        elif stype in ("scc", "cloud_ngfw", "custom_note"):
            region_display = ""
        else:
            region_display = row.get("region", region)

        values = [
            sno,
            row["name"],
            region_display,
            row.get("description", ""),
            row.get("unit_cost_str", ""),
            _currency(od),
            row.get("comment", ""),
        ]

        for ci, val in enumerate(values, start=1):
            c = ws.cell(row=row_idx, column=ci, value=val)
            bg = GRAY if row_idx % 2 == 0 else WHITE
            c.fill      = PatternFill("solid", fgColor=bg)
            c.border    = _thin_border()
            c.alignment = Alignment(horizontal="center" if ci in (1, 5, 6) else "left",
                                    vertical="center", wrap_text=True)

        # Wrap description + taller row if needed
        desc = row.get("description", "")
        if "\n" in desc or len(desc) > 50:
            ws.row_dimensions[row_idx].height = 48
        else:
            ws.row_dimensions[row_idx].height = 18

        row_idx += 1

    # ── TOTAL row ────────────────────────────────────────────────────────────
    ws.cell(row=row_idx, column=5, value="TOTAL")
    total_cell = ws.cell(row=row_idx, column=6, value=_currency(total_od))
    for ci in range(1, COLS + 1):
        c = ws.cell(row=row_idx, column=ci)
        c.font   = Font(bold=True)
        c.fill   = PatternFill("solid", fgColor=LIGHT_BLUE)
        c.border = _thin_border()
        c.alignment = Alignment(horizontal="center" if ci in (5, 6) else "left",
                                vertical="center")

    # ── Column widths ─────────────────────────────────────────────────────────
    col_widths = {1: 6, 2: 26, 3: 14, 4: 48, 5: 14, 6: 16, 7: 30}
    for ci, w in col_widths.items():
        ws.column_dimensions[get_column_letter(ci)].width = w

    return total_od, total_cud
