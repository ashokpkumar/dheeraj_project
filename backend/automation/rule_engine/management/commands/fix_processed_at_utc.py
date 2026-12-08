"""
Repair RuleEngineProcessed.processed_at values written before the UTC fix.

Old code saved processed_at with naive datetime.now() (server-local wall
clock), which Django stored as if it were UTC. ClaimsData.processed_date has
always used auto_now_add (true UTC), so each run's earliest claim timestamp is
the reference for its real time.

For each run whose processed_at differs from its first claim by more than
--threshold-minutes, the difference is rounded to the nearest 30 minutes (a
time-zone offset) and added to processed_at. Runs with no claims are shifted
by the most common offset found, but only if they are older than the newest
run that needed a fix.

Dry run by default. Pass --apply to write.
"""
from collections import Counter
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Min

from rule_engine.models import ClaimsData, RuleEngineProcessed

HALF_HOUR = 30 * 60


def _round_to_half_hour(delta):
    seconds = round(delta.total_seconds() / HALF_HOUR) * HALF_HOUR
    return timedelta(seconds=seconds)


class Command(BaseCommand):
    help = "Convert legacy server-local processed_at values to true UTC."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write the changes.")
        parser.add_argument("--threshold-minutes", type=int, default=20)

    def handle(self, *args, apply, threshold_minutes, **options):
        threshold = timedelta(minutes=threshold_minutes)
        first_claim = dict(
            ClaimsData.objects.values("rule_engine_id")
            .annotate(first=Min("processed_date"))
            .values_list("rule_engine_id", "first")
        )

        fixes, no_claims = [], []
        for run in RuleEngineProcessed.objects.order_by("id"):
            ref = first_claim.get(str(run.id)) or first_claim.get(run.id)
            if ref is None:
                no_claims.append(run)
                continue
            delta = ref - run.processed_at
            if abs(delta) > threshold:
                fixes.append((run, _round_to_half_hour(delta)))

        offsets = Counter(offset for _, offset in fixes)
        if fixes:
            common = offsets.most_common(1)[0][0]
            last_fixed_id = max(run.id for run, _ in fixes)
            fixes += [(run, common) for run in no_claims if run.id < last_fixed_id]

        for run, offset in sorted(fixes, key=lambda f: f[0].id):
            self.stdout.write(
                f"id={run.id} {run.rule_name}: {run.processed_at.isoformat()} "
                f"-> {(run.processed_at + offset).isoformat()} ({offset})"
            )
        self.stdout.write(
            f"{len(fixes)} row(s) to fix; offsets seen: "
            + (", ".join(f"{o} x{n}" for o, n in offsets.items()) or "none")
        )

        if not apply:
            self.stdout.write("Dry run: nothing written. Re-run with --apply.")
            return
        with transaction.atomic():
            for run, offset in fixes:
                run.processed_at += offset
                run.save(update_fields=["processed_at"])
        self.stdout.write(self.style.SUCCESS(f"Updated {len(fixes)} row(s)."))
