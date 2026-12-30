
"""Read-only monthly archive export and download receipt verification.

The ZIP is streamed directly from MEDIA_ROOT. This module does not delete
attachments or modify business records. The cleanup endpoint is a separate step.
"""
import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.http import StreamingHttpResponse
from django.db.models import Min
from django.utils import timezone

from . import models as m
from .customer_statement_export import (export_customer_statement, construction_projects_for_month,
                                        prepare_archive_pool_visits)
from .construction_statement_export import build_construction_statement

ATHENS = ZoneInfo("Europe/Athens")
CHUNK = 1024 * 1024
# Require a fresh export after enabling cleanup with construction statements.
ARCHIVE_FORMAT_VERSION = 2
SAME_DAY_MESSAGE = (
    "You must download the archive for the selected month today "
    "before deleting its files."
)


def today():
    return timezone.now().astimezone(ATHENS).date()


def month_bounds(month):
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(month or "")):
        raise ValidationError("Select a valid month (YYYY-MM).")
    try:
        start = date.fromisoformat(month + "-01")
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    except ValueError as exc:
        raise ValidationError("Select a valid month.") from exc
    if start > today():
        raise ValidationError("Future months cannot be archived.")
    return start, end


def record_day(value):
    if isinstance(value, datetime):
        return value.astimezone(ATHENS).date() if timezone.is_aware(value) else value.date()
    return value


def safe_component(value, fallback="Unnamed"):
    # Windows-compatible folders and filenames, including Greek and Unicode.
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(value or "")).strip(" .")
    value = value[:140].rstrip(" .") or fallback
    if value.split(".")[0].upper() in {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }:
        value = "_" + value
    return value


def customer_folder(customer):
    # ID suffix avoids merging two customers with identical names on Windows.
    return f"CUSTOMERS/{safe_component(customer.name)} [{customer.pk}]"


def group_folder(group):
    return f"ΚΟΙΝΟΧΡΗΣΤΑ/{safe_component(group.name)} [{group.pk}]"


def house_folder(house):
    if house and house.customer_id and not house.is_company_property:
        return customer_folder(house.customer)
    return "COMPANY" if house and house.is_company_property else "UNASSIGNED"


def invoice_folder(invoice):
    if invoice.grouped_villa_id and not invoice.grouped_as_normal:
        return group_folder(invoice.grouped_villa)
    if invoice.ownership == m.Ownership.COMPANY:
        return "COMPANY"
    house = invoice.house
    if not house and invoice.special_project_id:
        house = invoice.special_project.house
    return house_folder(house)


def attachment_records():
    """Yield every named attachment, including protected pending originals.

    All dates are business record dates (utility bills without an invoice
    date use billing_to). Files referenced by different months are tracked
    separately so cleanup can refuse to remove a still-needed reference.
    """
    def row(obj, field, day, folder, category, protected=False):
        name = getattr(obj, field).name
        if name:
            return {
                "source": name, "date": record_day(day),
                "folder": folder, "category": category,
                "reference": f"{obj._meta.label_lower}:{obj.pk}:{field}",
                "protected": protected,
            }
        return None

    def rows(query, convert):
        for obj in query.iterator(chunk_size=500):
            item = convert(obj)
            if item:
                yield item

    yield from rows(m.Invoice.objects.select_related(
        "house__customer", "grouped_villa", "special_project__house__customer"
    ), lambda o: row(o, "attachment", o.invoice_date, invoice_folder(o), "Invoices"))
    yield from rows(m.CustomerPayment.objects.select_related("customer"),
                    lambda o: row(o, "receipt", o.payment_date,
                                  customer_folder(o.customer), "Payment Receipts"))
    yield from rows(m.SupplierPayment.objects.all(),
                    lambda o: row(o, "receipt", o.payment_date, "COMPANY", "Payment Receipts"))
    yield from rows(m.Company_Gas.objects.all(),
                    lambda o: row(o, "invoice_pdf", o.date, "COMPANY", "Fuel"))
    yield from rows(m.GroupedVillaUtilityBill.objects.select_related("group"),
                    lambda o: row(o, "invoice_pdf", o.invoice_date, group_folder(o.group),
                                  "Water Bills" if o.bill_type == "water" else "Electricity Bills"))
    for model, category in ((m.HouseWaterBill, "Water Bills"),
                            (m.HouseElectricityBill, "Electricity Bills")):
        yield from rows(model.objects.select_related("house__customer"),
                        lambda o: row(o, "invoice_pdf", o.invoice_date or o.billing_to,
                                      house_folder(o.house), category))
    yield from rows(m.HouseWaterDelivery.objects.select_related("tank__house__customer"),
                    lambda o: row(o, "invoice_pdf", o.delivery_date,
                                  house_folder(o.tank.house), "Water Deliveries"))
    yield from rows(m.HouseInspection.objects.select_related("house__customer"),
                    lambda o: row(o, "photo", o.inspection_date,
                                  house_folder(o.house), "House Check Photos"))
    yield from rows(m.HouseWaterReading.objects.select_related("house__customer"),
                    lambda o: row(o, "photo", o.reading_date,
                                  house_folder(o.house), "Water Measurements"))
    yield from rows(m.HouseWaterTankReading.objects.select_related("tank__house__customer"),
                    lambda o: row(o, "photo", o.reading_date,
                                  house_folder(o.tank.house), "Water Measurements"))

    def visit(o):
        if o.inspection_id:
            return row(o, "file", o.inspection.inspection_date,
                       house_folder(o.inspection.house), "House Check Photos")
        if o.water_reading_id:
            return row(o, "file", o.water_reading.reading_date,
                       house_folder(o.water_reading.house), "Water Measurements")
        if o.tank_reading_id:
            return row(o, "file", o.tank_reading.reading_date,
                       house_folder(o.tank_reading.tank.house), "Water Measurements")
        return row(o, "file", o.created_at, "UNASSIGNED", "Visit Attachments", True)

    yield from rows(m.VisitAttachment.objects.select_related(
        "inspection__house__customer", "water_reading__house__customer",
        "tank_reading__tank__house__customer"
    ), visit)

    def pending(o):
        if not o.confirmed_at:
            return row(o, "attachment", o.created_at, "UNASSIGNED", "Invoice Inbox", True)
        if o.registered_invoice_id:
            return row(o, "attachment", o.registered_invoice.invoice_date,
                       invoice_folder(o.registered_invoice), "Invoice Originals")
        # Confirmed fuel scans have no registered_invoice link. Retain the
        # original under company inbox; protect it pending manual review.
        return row(o, "attachment", o.suggested_invoice_date or o.confirmed_at,
                   "COMPANY", "Invoice Originals", True)

    yield from rows(m.PendingInvoice.objects.select_related(
        "registered_invoice__house__customer", "registered_invoice__grouped_villa",
        "registered_invoice__special_project__house__customer"
    ), pending)


def source_path(name):
    root = Path(settings.MEDIA_ROOT).resolve()
    rel = PurePosixPath(name)
    if rel.is_absolute() or ".." in rel.parts or "\\" in name:
        raise ValidationError("Unsafe attachment path.")
    target = root.joinpath(*rel.parts)
    if target.resolve() != target or target == root:
        raise ValidationError("Unsafe attachment path.")
    return target


def attachment_references():
    all_refs = defaultdict(list)
    for row in attachment_records():
        all_refs[row["source"]].append(row)
    return all_refs


def inventory(month, all_refs=None):
    start, end = month_bounds(month)
    if all_refs is None:
        all_refs = attachment_references()

    selected = []
    for name, refs in all_refs.items():
        matches = [r for r in refs if r["date"] and start <= r["date"] < end
                   and not (r["protected"] and r["folder"] == "UNASSIGNED")]
        if not matches:
            continue
        path = source_path(name)
        available = path.is_file()
        # Shared attachments must remain if any linked record is outside the
        # chosen month or is a protected original/pending document.
        deletable = available and all(
            r["date"] and start <= r["date"] < end and not r["protected"]
            and r["folder"] != "UNASSIGNED" for r in refs
        )
        selected.append({
            "source": name, "size": path.stat().st_size if available else 0,
            "available": available, "deletable": bool(deletable),
            "destinations": sorted({(r["folder"], r["category"]) for r in matches},
                                   key=lambda x: (x[0].casefold(), x[1])),
            "references": sorted(r["reference"] for r in refs),
        })
    return sorted(selected, key=lambda item: (
        item["destinations"][0][0].casefold(), item["source"].casefold()
    ))


def receipt_path(month, user_id):
    month_bounds(month)
    # Outside the uploaded media root: not reachable through signed media URLs.
    folder = Path(settings.MEDIA_ROOT).resolve().parent / ".archive_receipts"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder / f"{int(user_id)}-{month}.json"


def write_receipt(path, receipt):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(receipt, handle, ensure_ascii=False)
        except Exception:
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def same_day_receipt(month, user_id):
    try:
        receipt = json.loads(receipt_path(month, user_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (receipt.get("month") != month or receipt.get("user_id") != int(user_id)
            or receipt.get("date") != today().isoformat()
            or receipt.get("completed") is not True
            or receipt.get("format_version") != ARCHIVE_FORMAT_VERSION):
        return None
    return receipt


def archive_status(month, user_id):
    items = inventory(month)
    usage = shutil.disk_usage(settings.MEDIA_ROOT)
    return {
        "month": month,
        "used_bytes": usage.used, "total_bytes": usage.total,
        "free_bytes": usage.free,
        "available_files": sum(i["available"] for i in items),
        "available_bytes": sum(i["size"] for i in items),
        "missing_files": sum(not i["available"] for i in items),
        "deletable_files": sum(i["deletable"] for i in items),
        "deletable_bytes": sum(i["size"] for i in items if i["deletable"]),
        "downloaded_today": same_day_receipt(month, user_id) is not None,
    }


class ZipBuffer:
    """A non-seekable ZIP output sink, drained after each chunk."""
    def __init__(self):
        self.data = bytearray()

    def write(self, data):
        self.data.extend(data)
        return len(data)

    def flush(self):
        pass

    def drain(self):
        result = bytes(self.data)
        self.data.clear()
        return result


def file_digest(path):
    with path.open("rb") as handle:
        h = hashlib.sha256()
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def export_history_path(month, user_id):
    return receipt_path(month, user_id).with_name(f"history-{int(user_id)}-{month}.json")


def previously_exported(month, user_id):
    # History survives cleanup; old receipts are also recognized.
    for path in (export_history_path(month, user_id), receipt_path(month, user_id)):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if (data.get("month") == month and data.get("user_id") == int(user_id)
                    and data.get("completed") is True
                    and data.get("format_version") == ARCHIVE_FORMAT_VERSION):
                return True
        except (OSError, ValueError):
            pass
    return False


def pending_archives(user_id):
    """All months with online files, plus months whose statements were not exported.

    Start with the earliest dated business record, not a fixed 3/6-month window.
    Months with retained files are deliberately included again so one download
    can authorize same-day cleanup for every month.
    """
    refs = attachment_references()
    starts = [r["date"] for rows in refs.values() for r in rows
              if r["date"] and not (r["protected"] and r["folder"] == "UNASSIGNED")]
    for model, field in (
        (m.VillaProgram, "start_date"), (m.GroupedVillaProgram, "start_date"),
        (m.WorkEntry, "work_date"), (m.Invoice, "invoice_date"),
        (m.CustomerPayment, "payment_date"), (m.SupplierPayment, "payment_date"),
        (m.Company_Gas, "date"), (m.DepartmentCost, "cost_date"),
        (m.HouseInspection, "inspection_date"), (m.HouseWaterReading, "reading_date"),
        (m.HouseWaterTankReading, "reading_date"), (m.ExtraCheck, "check_date"),
        (m.PoolMaintenance, "maintenance_date"), (m.SpecialProject, "start_date"),
        (m.GroupedVillaUtilityBill, "invoice_date"),
        (m.HouseWaterBill, "billing_to"), (m.HouseElectricityBill, "billing_to"),
        (m.HouseWaterDelivery, "delivery_date"),
    ):
        value = model.objects.aggregate(first=Min(field))["first"]
        if value:
            starts.append(record_day(value))
    current = today().replace(day=1)
    first = min([current, *starts]).replace(day=1)
    months = {}
    while first <= current:
        key = first.strftime("%Y-%m")
        items = inventory(key, refs)
        if any(i["available"] for i in items) or key == current.strftime("%Y-%m") or not previously_exported(key, user_id):
            months[key] = items
        first = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    return months


def pending_archive_status(user_id):
    months = pending_archives(user_id)
    return {
        "months": list(months),
        "available_bytes": sum(i["size"] * len(i["destinations"]) for items in months.values()
                               for i in items if i["available"]),
    }


def export_month(month, user_id, communal_pdf):
    month_bounds(month)
    return export_months({month: inventory(month)}, user_id, communal_pdf)


def export_all_pending(user_id, communal_pdf):
    return export_months(pending_archives(user_id), user_id, communal_pdf, bulk=True)


def export_months(months, user_id, communal_pdf, bulk=False):
    """Stream one ZIP, publishing per-month receipts only after completion."""
    if not months:
        raise ValidationError("No months are available for export.")
    for month in months:
        receipt_path(month, user_id).unlink(missing_ok=True)

    def stream():
        from .views import company_gas_pdf
        from .customer_statement_export import communal_ledger
        ledger = communal_ledger(timezone.localdate())
        sink = ZipBuffer()
        manifests = {}
        used_names = set()

        def unique(name):
            candidate = name
            p = PurePosixPath(name)
            n = 1
            while candidate.casefold() in used_names:
                n += 1
                candidate = str(p.with_name(f"{p.stem} ({n}){p.suffix}"))
            used_names.add(candidate.casefold())
            return candidate

        with zipfile.ZipFile(sink, mode="w", compression=zipfile.ZIP_STORED,
                             allowZip64=True) as archive:
            for month, items in months.items():
                start, _ = month_bounds(month)
                label = start.strftime("%Y-%m %B")
                manifest = []
                manifests[month] = manifest
                index_name = f"Archive_Index_{month}.json" if bulk else "Archive_Index.json"
                archive.writestr(unique(f"COMPANY/{label}/Company_Gas_{month}.pdf"), company_gas_pdf(month).content)
                yield sink.drain()
                prepare_archive_pool_visits(month)
                for customer in m.Customer.objects.order_by("name", "pk").iterator():
                    pdf = export_customer_statement(customer, month=month, output_format="pdf",
                                                    pool_prepared=True, only_if_due=True, ledger=ledger)
                    # No amount due: skip rendering/exporting the management statement.
                    # Still archive every source attachment and separate project report.
                    if pdf is not None:
                        if pdf.status_code != 200 or not pdf.content.startswith(b"%PDF"):
                            raise RuntimeError("Customer PDF generation failed.")
                        archive.writestr(unique(f"{customer_folder(customer)}/{label}/"
                                                f"Customer_Statement_{month}.pdf"), pdf.content)
                        yield sink.drain()

                    # Separate project statements, including confidential customers
                    # (selected by the management-only monthly export).
                    for project in construction_projects_for_month(customer, month):
                        project_folder = f"{safe_component(project.title)} [{project.project_number}]"
                        project_pdf = build_construction_statement(project, month=month)
                        archive.writestr(unique(
                            f"{customer_folder(customer)}/{label}/Construction Projects/"
                            f"{project_folder}/Construction_Statement_{month}.pdf"
                        ), project_pdf)
                        yield sink.drain()

                for group in m.GroupedVilla.objects.order_by("name", "pk").iterator():
                    pdf = communal_pdf(group, month)
                    if not pdf.startswith(b"%PDF"):
                        raise RuntimeError("Communal PDF generation failed.")
                    archive.writestr(unique(f"{group_folder(group)}/{label}/"
                                            f"Communal_Statement_{month}.pdf"), pdf)
                    yield sink.drain()

                for item in items:
                    record = {**item, "archive_paths": [], "sha256": None}
                    manifest.append(record)
                    if not item["available"]:
                        continue
                    path = source_path(item["source"])
                    expected_hash = None
                    for folder, category in item["destinations"]:
                        original = safe_component(PurePosixPath(item["source"]).name)
                        dest = unique(f"{folder}/{label}/{category}/{original}")
                        h = hashlib.sha256()
                        count = 0
                        with path.open("rb") as source, archive.open(dest, "w", force_zip64=True) as target:
                            while chunk := source.read(CHUNK):
                                target.write(chunk)
                                h.update(chunk)
                                count += len(chunk)
                                yield sink.drain()
                        yield sink.drain()
                        digest = h.hexdigest()
                        if count != item["size"] or (expected_hash and digest != expected_hash):
                            raise RuntimeError("Attachment changed during export. Download again.")
                        expected_hash = digest
                        record["archive_paths"].append(dest)
                        record["sha256"] = digest
                archive.writestr(index_name, json.dumps({
                    "month": month, "files": manifest,
                }, ensure_ascii=False, indent=2).encode("utf-8"))
                yield sink.drain()
        yield sink.drain()
        for month, manifest in manifests.items():
            receipt = {
                "month": month, "date": today().isoformat(), "user_id": int(user_id),
                "completed": True, "format_version": ARCHIVE_FORMAT_VERSION, "files": manifest,
            }
            write_receipt(receipt_path(month, user_id), receipt)
            write_receipt(export_history_path(month, user_id), {
                k: v for k, v in receipt.items() if k != "files"
            })

    response = StreamingHttpResponse(stream(), content_type="application/zip")
    filename = f"Paros_Katoikia_{min(months)}_to_{max(months)}.zip" if bulk else f"Paros_Katoikia_{next(iter(months))}.zip"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    return response


def verified_deletion_paths(month, user_id):
    """Read-only preflight for cleanup. Never deletes a file or database row."""
    receipt = same_day_receipt(month, user_id)
    if receipt is None:
        raise ValidationError(SAME_DAY_MESSAGE, code="archive_same_day_required")
    current = inventory(month)
    recorded = {i["source"]: i for i in receipt["files"]}
    if set(recorded) != {i["source"] for i in current}:
        raise ValidationError("The monthly file list changed. Download it again.")
    paths = []
    for item in current:
        previous = recorded[item["source"]]
        for field in ("available", "size", "deletable", "references"):
            if item[field] != previous[field]:
                raise ValidationError("The monthly files changed. Download the archive again.")
        if item["available"]:
            path = source_path(item["source"])
            if file_digest(path) != previous["sha256"]:
                raise ValidationError("An attachment changed. Download the archive again.")
            if item["deletable"]:
                paths.append(path)
    return paths
