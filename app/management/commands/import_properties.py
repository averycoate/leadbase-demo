"""Import Property rows from a CSV, matched on external_id.

Each row is validated with full_clean() in its own savepoint, so one bad row doesn't stop the rest.
"""

import csv
from collections import Counter
from decimal import Decimal, InvalidOperation

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from app.geo import fill_missing

from ...models import TRACKED_CHANGE_FIELDS, Property, PropertyChange

SKIP = object()  # "leave the model default in place"
UNSET = object()  # "this CSV has no such column"

TRUE_VALUES = {"true", "t", "1", "yes", "y"}
FALSE_VALUES = {"false", "f", "0", "no", "n"}
INT_KINDS = {
    "IntegerField",
    "BigIntegerField",
    "SmallIntegerField",
    "PositiveIntegerField",
    "PositiveSmallIntegerField",
    "PositiveBigIntegerField",
}
TEXT_KINDS = {"CharField", "TextField", "EmailField", "SlugField", "URLField"}
ALIASES = {"record_id": "external_id"}  # old demo CSV header -> model field


def convert_value(field, raw):
    """Convert one CSV cell to the Python type `field` expects.

    Returns SKIP when the cell is blank and the field has a default.
    Raises ValueError with a readable message when the cell can't be converted.
    """
    raw = (raw or "").strip()
    kind = field.get_internal_type()

    if raw == "":
        if field.null:
            return None
        if kind in TEXT_KINDS:
            return ""
        if field.has_default():
            return SKIP
        raise ValueError("a value is required")

    if kind == "BooleanField":
        low = raw.lower()
        if low in TRUE_VALUES:
            return True
        if low in FALSE_VALUES:
            return False
        raise ValueError(f"'{raw}' is not a boolean (use True/False)")

    if kind in INT_KINDS:
        try:
            number = Decimal(raw.replace(",", ""))
        except InvalidOperation:
            raise ValueError(f"'{raw}' is not a whole number")
        if not number.is_finite() or number != number.to_integral_value():
            raise ValueError(f"'{raw}' is not a whole number")
        return int(number)

    if kind == "DecimalField":
        try:
            number = Decimal(raw.replace(",", "").lstrip("$"))
        except InvalidOperation:
            raise ValueError(f"'{raw}' is not a number")
        if not number.is_finite():
            raise ValueError(f"'{raw}' is not a finite number")
        return number

    if kind == "FloatField":
        try:
            return float(raw)
        except ValueError:
            raise ValueError(f"'{raw}' is not a number")

    if kind == "DateField":
        try:
            parsed = parse_date(raw)
        except ValueError:
            parsed = None
        if parsed is None:
            raise ValueError(f"'{raw}' is not a valid date (use YYYY-MM-DD)")
        return parsed

    if kind == "DateTimeField":
        try:
            parsed = parse_datetime(raw)
        except ValueError:
            parsed = None
        if parsed is None:
            raise ValueError(f"'{raw}' is not a valid datetime (use YYYY-MM-DD HH:MM:SS)")
        return parsed

    return raw


def split_names(raw):
    return [part.strip() for chunk in (raw or "").split(";") for part in chunk.split(",") if part.strip()]


def flatten_validation_error(exc):
    if hasattr(exc, "message_dict"):
        return [f"{name}: {'; '.join(msgs)}" for name, msgs in exc.message_dict.items()]
    return list(exc.messages)


class Command(BaseCommand):
    help = "Import Property records from a CSV file (validates every row, reports failures)."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", help="Path to the CSV file")
        parser.add_argument(
            "--model", default="", help="Model as app_label.ModelName (default: finds the model named Property)"
        )
        parser.add_argument("--dry-run", action="store_true", help="Validate everything and report, but save nothing")
        parser.add_argument(
            "--wipe-demo", action="store_true", help="Delete existing rows with demo_only=True before importing"
        )
        parser.add_argument(
            "--owner-username",
            default="",
            help="Assign every imported row to this user (overridden by an owner_username column)",
        )
        parser.add_argument(
            "--errors-file", default="", help="Write failed rows (plus an import_errors column) to this CSV"
        )
        parser.add_argument(
            "--max-errors-shown", type=int, default=25, help="How many failures to print in the console (default 25)"
        )
        parser.add_argument(
            "--fail-on-error", action="store_true", help="Exit with a non-zero status if any row failed"
        )

    def _get_model(self, label):
        if label:
            try:
                return apps.get_model(label)
            except (LookupError, ValueError) as exc:
                raise CommandError(f"Could not find model '{label}': {exc}")
        matches = [item for item in apps.get_models() if item.__name__ == "Property"]
        if len(matches) != 1:
            raise CommandError("Could not uniquely find a model named Property; pass --model app_label.Property")
        return matches[0]

    def _lookup_users(self, names, cache):
        User = get_user_model()
        users, missing = [], []
        for name in names:
            if name not in cache:
                cache[name] = User.objects.filter(**{User.USERNAME_FIELD: name}).first()
            (users if cache[name] else missing).append(cache[name] or name)
        return users, missing

    def handle(self, *args, **options):
        Model = self._get_model(options["model"])
        dry_run = options["dry_run"]

        try:
            handle = open(options["csv_path"], newline="", encoding="utf-8-sig")
        except OSError as exc:
            raise CommandError(f"Cannot open CSV: {exc}")

        with handle:
            reader = csv.DictReader(handle)
            headers = [item.strip() for item in (reader.fieldnames or []) if item and item.strip()]
            if not headers:
                raise CommandError("The CSV has no header row.")

            model_fields = {
                concrete_field.name: concrete_field
                for concrete_field in Model._meta.concrete_fields
                if concrete_field.editable and not concrete_field.primary_key and not concrete_field.is_relation
            }
            # header -> model field name (aliases only apply if the real name isn't present)
            colmap, ignored = {}, []
            for header in headers:
                target = header
                if header in ALIASES and ALIASES[header] not in headers:
                    target = ALIASES[header]
                if target in model_fields:
                    colmap[header] = target
                elif header not in ("owner_username", "saved_by_usernames"):
                    ignored.append(header)
            if "address" not in colmap.values():
                raise CommandError("The CSV has no 'address' column - is this the right file?")

            default_owner = None
            if options["owner_username"]:
                found, missing = self._lookup_users([options["owner_username"]], {})
                if missing:
                    raise CommandError(f"--owner-username: no user named '{options['owner_username']}'")
                default_owner = found[0]

            user_cache = {}
            has_owner_col = "owner_username" in headers
            has_saved_col = "saved_by_usernames" in headers
            seen_external = {}
            created = updated = blank = 0
            failures = []
            # Change log (Property only): which tracked fields changed, how often.
            tracked_fields = set(TRACKED_CHANGE_FIELDS) if Model is Property else set()
            changed_properties = 0
            changed_ids = []
            changed_field_counts = Counter()

            with transaction.atomic():
                if options["wipe_demo"]:
                    if any(concrete_field.name == "demo_only" for concrete_field in Model._meta.concrete_fields):
                        count = Model.objects.filter(demo_only=True).count()
                        Model.objects.filter(demo_only=True).delete()
                        self.stdout.write(f"Deleted {count} existing demo_only rows.")
                    else:
                        raise CommandError("--wipe-demo needs a demo_only field on the model.")

                for line_no, row in enumerate(reader, start=2):
                    if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
                        blank += 1
                        continue

                    errors, values = [], {}
                    for header, name in colmap.items():
                        try:
                            value = convert_value(model_fields[name], row.get(header))
                        except ValueError as exc:
                            errors.append(f"{header}: {exc}")
                            continue
                        if value is not SKIP:
                            values[name] = value

                    external_id = values.get("external_id")
                    if external_id:
                        if external_id in seen_external:
                            errors.append(f"external_id: duplicate of line {seen_external[external_id]} in this file")
                        else:
                            seen_external[external_id] = line_no

                    owner = default_owner if default_owner else UNSET
                    if has_owner_col and (row.get("owner_username") or "").strip():
                        found, missing = self._lookup_users([row["owner_username"].strip()], user_cache)
                        if missing:
                            errors.append(f"owner_username: no user named '{missing[0]}'")
                        else:
                            owner = found[0]

                    saved_users = UNSET
                    if has_saved_col:
                        found, missing = self._lookup_users(split_names(row.get("saved_by_usernames")), user_cache)
                        if missing:
                            errors.append(
                                "saved_by_usernames: no user named " + ", ".join(f"'{item}'" for item in missing)
                            )
                        else:
                            saved_users = found

                    if errors:
                        failures.append((line_no, external_id or "", errors, row))
                        continue

                    try:
                        with transaction.atomic():  # savepoint: a bad row can't poison the rest
                            instance = Model.objects.filter(external_id=external_id).first() if external_id else None
                            is_new = instance is None
                            if is_new:
                                instance = Model()
                            before = {name: getattr(instance, name) for name in values}
                            for name, value in values.items():
                                setattr(instance, name, value)
                            if owner is not UNSET:
                                instance.owner = owner
                            instance.full_clean()
                            # Re-importing an unchanged row re-saves it; only a real change
                            # moves "Last Data Update" (full_clean has normalized the values).
                            changed = (
                                []
                                if is_new
                                else [name for name, old in before.items() if getattr(instance, name) != old]
                            )
                            now = timezone.now()
                            if changed and hasattr(instance, "data_updated_at"):
                                instance.data_updated_at = now
                            instance.save()
                            logged = [name for name in changed if name in tracked_fields]
                            if logged:
                                PropertyChange.objects.bulk_create(
                                    [
                                        PropertyChange(
                                            property=instance,
                                            field_name=name,
                                            changed_at=now,
                                            old_value=PropertyChange.to_text(before[name]),
                                            new_value=PropertyChange.to_text(getattr(instance, name)),
                                        )
                                        for name in logged
                                    ]
                                )
                            if saved_users is not UNSET:
                                # Add only: never undo saves users made in the app.
                                instance.saved_by.add(*saved_users)
                    except ValidationError as exc:
                        failures.append((line_no, external_id or "", flatten_validation_error(exc), row))
                        continue
                    except Exception as exc:
                        failures.append((line_no, external_id or "", [f"{type(exc).__name__}: {exc}"], row))
                        continue

                    created += is_new
                    updated += not is_new
                    if logged:
                        changed_properties += 1
                        changed_field_counts.update(logged)
                        changed_ids.append(instance.pk)

                if dry_run:
                    transaction.set_rollback(True)

        if not dry_run:  # map spots for rows without latitude/longitude
            fill_missing(Model.objects.all())

        out = self.stdout.write
        out("")
        out(f"File: {options['csv_path']}")
        if ignored:
            out(
                self.style.WARNING(
                    f"Ignored CSV columns with no matching model field ({len(ignored)}): {', '.join(ignored)}"
                )
            )
        if not any(h in ("external_id", "record_id") for h in headers):
            out(self.style.WARNING("No external_id column: re-running this import will create duplicates."))
        label = " (DRY RUN - nothing was saved)" if dry_run else ""
        out(
            self.style.SUCCESS(f"Created: {created}   Updated: {updated}")
            + f"   Failed: {len(failures)}   Blank lines skipped: {blank}{label}"
        )
        if changed_properties:
            parts = ", ".join(f"{count} {name.replace('_', ' ')}" for name, count in changed_field_counts.most_common())
            out(
                f"Changes logged: {changed_properties} propert{'y' if changed_properties == 1 else 'ies'} changed ({parts})"
            )
        elif tracked_fields and updated:
            out("Changes logged: none of the tracked fields changed")

        if failures:
            shown = options["max_errors_shown"]
            out(self.style.ERROR(f"\n{len(failures)} row(s) failed:"))
            for line_no, ext, msgs, _row in failures[:shown]:
                out(f"  line {line_no} [{ext or 'no external_id'}]: " + " | ".join(msgs))
            if len(failures) > shown:
                out(f"  ... and {len(failures) - shown} more (use --errors-file to see all)")

            if options["errors_file"]:
                with open(options["errors_file"], "w", newline="", encoding="utf-8") as fh:
                    writer = csv.writer(fh)
                    writer.writerow(headers + ["import_errors"])
                    for _line, _ext, msgs, row in failures:
                        writer.writerow([row.get(h, "") for h in headers] + [" | ".join(msgs)])
                out(f"Failed rows written to {options['errors_file']}")

        if failures and options["fail_on_error"]:
            raise CommandError(f"{len(failures)} row(s) failed to import.")
