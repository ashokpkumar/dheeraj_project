import json

from app_logging import get_logger

logger = get_logger(__name__)

from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import ClaimsData, RuleEdge, RuleEngine, RuleLogic, RuleList, RuleEngineProcessed
from .registry import get_all_functions
from .executor import GraphRuleExecutor as RuleExecutor
from .utils import topological_sort
from .serializers import RuleEngineSerializer, RuleListSerializer
# from ..scheduler import load_active_jobs
from rest_framework.decorators import api_view
from rest_framework.response import Response

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.db.models import Sum
from django.db.models.functions import TruncDate, TruncWeek, TruncMonth
from django.utils.dateparse import parse_date

from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError

from rule_engine.models import RuleLogic, ParamModel


# backend/views.py
import csv
from datetime import datetime, timezone as datetime_timezone
from django.http import StreamingHttpResponse, HttpResponseBadRequest
from django.utils import timezone


from math import ceil
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError

class StandardResultsSetPagination(PageNumberPagination):
    page_size_query_param = "limit"
    max_page_size = 500

    def get_paginated_response(self, data):
        total_pages = ceil(self.page.paginator.count / self.page_size)
        return Response({
            "count": self.page.paginator.count,
            "total_pages": total_pages,
            "current_page": self.page.number,
            "results": data,
        })


def _utc_isoformat(value):
    if timezone.is_naive(value):
        value = timezone.make_aware(value, datetime_timezone.utc)
    return value.astimezone(datetime_timezone.utc).isoformat().replace("+00:00", "Z")


def _request_tz(params):
    """Viewer's IANA time zone (?tz=America/Chicago); defaults to UTC.

    Timestamps are always stored and returned in UTC. The zone is only used
    to decide which calendar day a timestamp belongs to, so the day buckets
    and day filters match what the UI shows in local time.
    """
    name = params.get("tz") or "UTC"
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValidationError({"tz": f"Unknown time zone: {name}"})


def _local_day_range_filter(field, start_date_str, end_date_str, tz):
    """Filter kwargs selecting whole local days [start_date, end_date] in tz,
    expressed as UTC instants so the database compares stored UTC values."""
    filters = {}
    start_date = parse_date(start_date_str) if start_date_str else None
    end_date = parse_date(end_date_str) if end_date_str else None
    if start_date:
        filters[f"{field}__gte"] = datetime.combine(start_date, time.min, tzinfo=tz)
    if end_date:
        filters[f"{field}__lt"] = datetime.combine(
            end_date + timedelta(days=1), time.min, tzinfo=tz
        )
    return filters


def _local_period_start(value, group_by, tz):
    if timezone.is_naive(value):
        value = timezone.make_aware(value, datetime_timezone.utc)
    day = value.astimezone(tz).date()
    if group_by == "week":
        return day - timedelta(days=day.weekday())  # ISO week, Monday start
    if group_by == "month":
        return day.replace(day=1)
    return day


@api_view(["GET"])
def dashboard(request):
    params = request.query_params
    aggregate = params.get("aggregate") == "true"
    tz = _request_tz(params)

    qs = RuleEngineProcessed.objects.all().order_by("-processed_at", "-id")

    # -------- DATE FILTERING (local days of the viewer's time zone) --------
    start_date_str = params.get("start_date")
    end_date_str = params.get("end_date")
    qs = qs.filter(**_local_day_range_filter(
        "processed_at", start_date_str, end_date_str, tz
    ))

    paginator = StandardResultsSetPagination()
    paginator.page_size = 10  # Default page size

    # ---------------- LIST MODE ----------------
    if not aggregate:
        page = paginator.paginate_queryset(qs, request)
        data = [
            {
                "id": obj.id,
                "rule_engine": {
                    "id": obj.rule_engine_id,
                    "rule_name": obj.rule_name,
                },
                "processed_at": _utc_isoformat(obj.processed_at),
                "claims_count": obj.claims_count,
            }
            for obj in page
        ]
        response = paginator.get_paginated_response(data)

        # ---------------- CLAIMS STATUS SUMMARY ----------------
        # Same local-day window as the rows above, so the cards and the
        # day-wise total agree.
        claims_qs = ClaimsData.objects.filter(**_local_day_range_filter(
            "processed_date", start_date_str, end_date_str, tz
        ))

        total_count = claims_qs.count()
        
        # Anything containing this text = Already Released
        already_released_count = claims_qs.filter(
        status__icontains="FBR 15   NO FOLLOW UP FOR THIS SELECTION"
        ).count()
        
        # Only exact DONE.
        processed_count = claims_qs.filter(
        status__iexact="DONE."
        ).count()

        # Everything else
        unprocessed_count = (total_count - processed_count - already_released_count)
        

        response.data["claims_summary"] = {
        "processed": processed_count,
        "already_released": already_released_count,
        "unprocessed": unprocessed_count,
        "total": total_count,
        }
        return response

    # ---------------- AGGREGATE MODE ----------------
    group_by = params.get("group_by")
    if group_by not in ("day", "week", "month"):
        logger.warning("dashboard: invalid group_by=%r", group_by,
                       extra={"event_name": "validation_failed", "success": False})
        raise ValidationError({"group_by": "day, week, month required"})

    # Bucket in Python using the viewer's zone (DST-correct and independent
    # of the database's time-zone support).
    totals = {}
    for processed_at, claims_count in qs.values_list("processed_at", "claims_count"):
        key = _local_period_start(processed_at, group_by, tz)
        totals[key] = totals.get(key, 0) + (claims_count or 0)

    rows = [
        {"period_start": key.isoformat(), "claims_count": totals[key]}
        for key in sorted(totals, reverse=True)
    ]
    page = paginator.paginate_queryset(rows, request)
    return paginator.get_paginated_response(page)




@api_view(["GET"])
def discover_functions(request):

    functions = RuleLogic.objects.all()

    result = []

    for function in functions:

        inputs = _get_params(function.input_params)

        outputs = _get_params(function.output_params)

        result.append({
            "function_name": function.function_name,
            "inputs": inputs,
            "outputs": outputs,
            "tag":   function.tag,
            "color": function.color,
        })

    return Response(result)


def _get_params(parameter_group_id):

    if not parameter_group_id:
        return []

    params = ParamModel.objects.filter(
        parameter_group_id=parameter_group_id
    ).exclude(param_name="__group__")

    return [
        {
            "name": param.param_name,
            "type": param.param_type,
            "options": param.param_options,
            "default": param.param_default,
        }
        for param in params
    ]


from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status

from .models import RuleEngine, RuleList, RuleLogic, RuleEdge
@api_view(["POST"])
def save_rule(request):

    rule_name = request.data.get("rule_name")
    nodes = request.data.get("nodes")
    edges = request.data.get("edges")
    rule_id = request.data.get("rule_id")  # Present only in edit mode

    # -------- VALIDATION --------
    logger.info("save_rule: mode=%s rule_name=%r nodes=%s edges=%s",
                "edit" if rule_id else "create", rule_name,
                len(nodes) if nodes else 0, len(edges) if edges else 0,
                extra={"event_name": "rule_save_started", "rule_engine_id": rule_id})
    if not rule_name:
        logger.warning("save_rule rejected: rule_name is required", extra={"event_name": "validation_failed"})
        return Response(
            {"error": "rule_name is required"},
            status=status.HTTP_400_BAD_REQUEST
        )

    if not nodes:
        logger.warning("save_rule rejected: nodes are required", extra={"event_name": "validation_failed"})
        return Response(
            {"error": "nodes are required"},
            status=status.HTTP_400_BAD_REQUEST
        )

    if edges is None:
        logger.warning("save_rule rejected: edges are required", extra={"event_name": "validation_failed"})
        return Response(
            {"error": "edges are required (can be empty list)"},
            status=status.HTTP_400_BAD_REQUEST
        )
    existing_rule = RuleEngine.objects.filter(rule_name=rule_name).first()
    if not  rule_id and existing_rule :
        logger.warning("save_rule rejected: rule name %r already exists", rule_name,
                       extra={"event_name": "validation_failed"})
        return Response(
               f"Rule with name '{rule_name}' Already found",
                status=status.HTTP_400_BAD_REQUEST
                
            )
    # Add IDs to edges if missing
    for i, edge in enumerate(edges):
        if "id" not in edge:
            edge["id"] = f"edge-{i+1}"

    # -------- EDIT MODE: UPDATE EXISTING RULE IN-PLACE --------
    if rule_id:
        try:
            rule_engine = RuleEngine.objects.get(id=rule_id)
        except RuleEngine.DoesNotExist:
            logger.warning("save_rule: rule %s not found", rule_id,
                           extra={"event_name": "rule_not_found", "rule_engine_id": rule_id})
            return Response(
                {"error": f"Rule with id '{rule_id}' not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        # Update top-level fields on the existing record (id stays the same)
        rule_engine.rule_name = rule_name
        rule_engine.reactflow_json = {"nodes": nodes, "edges": edges}
        rule_engine.save()

        # Clear only the child nodes and edges — reporting rows keep their FK intact
        RuleEdge.objects.filter(rule_engine=rule_engine).delete()
        RuleList.objects.filter(rule_engine=rule_engine).delete()

    # -------- CREATE MODE: NEW RULE ENGINE --------
    else:
        rule_engine = RuleEngine.objects.create(
            rule_name=rule_name,
            reactflow_json={"nodes": nodes, "edges": edges}
        )

    # -------- REBUILD NODES --------
    node_instance_map = {}

    for index, node in enumerate(nodes):

        node_id = node.get("id")
        data = node.get("data", {})

        function_name = data.get("function_name")
        params = data.get("params", {})

        if not function_name:
            logger.warning("save_rule rejected: function_name missing in node %s", node_id,
                           extra={"event_name": "validation_failed", "rule_engine_id": rule_engine.id})
            return Response(
                {"error": f"function_name missing in node {node_id}"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verify the function exists in RuleLogic
        # (for validation, but don't create a FK relationship)
        try:
            rule_logic = RuleLogic.objects.get(
                function_name=function_name
            )
        except RuleLogic.DoesNotExist:
            logger.warning("save_rule rejected: function %r not registered", function_name,
                           extra={"event_name": "validation_failed", "rule_engine_id": rule_engine.id})
            return Response(
                {"error": f"Function '{function_name}' not registered"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Store function_name as a string, not as a FK reference
        rule_node = RuleList.objects.create(
            rule_engine=rule_engine,
            function_name=function_name,
            rule_function_order=index,
            params=params
        )

        node_instance_map[node_id] = rule_node

    # -------- REBUILD EDGES --------
    for edge in edges:

        source_id = edge.get("source")
        target_id = edge.get("target")
        condition = edge.get("condition")

        if source_id not in node_instance_map:
            logger.warning("save_rule rejected: invalid source node %s", source_id,
                           extra={"event_name": "validation_failed", "rule_engine_id": rule_engine.id})
            return Response(
                {"error": f"Invalid source node: {source_id}"},
                status=status.HTTP_400_BAD_REQUEST
            )

        if target_id not in node_instance_map:
            logger.warning("save_rule rejected: invalid target node %s", target_id,
                           extra={"event_name": "validation_failed", "rule_engine_id": rule_engine.id})
            return Response(
                {"error": f"Invalid target node: {target_id}"},
                status=status.HTTP_400_BAD_REQUEST
            )

        RuleEdge.objects.create(
            rule_engine=rule_engine,
            source=node_instance_map[source_id],
            target=node_instance_map[target_id],
            condition=condition
        )

    logger.info("Rule %s: id=%s name=%r nodes=%s edges=%s",
                "updated" if rule_id else "created", rule_engine.id, rule_name, len(nodes), len(edges),
                extra={"event_name": "rule_saved", "rule_engine_id": rule_engine.id, "rule_name": rule_name,
                       "success": True})
    return Response(
        {
            "message": "Rule updated successfully" if rule_id else "Rule saved successfully",
            "rule_engine_id": rule_engine.id
        },
        status=status.HTTP_201_CREATED
    )

# API 3: Execute Rule (Debug)

@api_view(["POST"])
def execute_rule(request, rule_id):
    rule_engine = RuleEngine.objects.filter(id=rule_id).first()
    if not rule_engine:
        logger.warning("execute_rule: rule %s not found", rule_id,
                       extra={"event_name": "rule_not_found", "rule_engine_id": rule_id})
        return Response(
            {"error": f"Rule with id '{rule_id}' not found"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    logger.info("Manual execution requested: rule_id=%s name=%r", rule_id, rule_engine.rule_name,
                extra={"event_name": "manual_execution_requested", "rule_engine_id": rule_id,
                       "rule_name": rule_engine.rule_name})
    executor = RuleExecutor(rule_id,True)

    result = executor.execute()
    logger.info("Manual execution finished: rule_id=%s nodes_executed=%s", rule_id, len(result or []),
                extra={"event_name": "manual_execution_finished", "rule_engine_id": rule_id,
                       "rule_name": rule_engine.rule_name, "success": True})

    return Response({"success":True})


# API 4: List Rules

@api_view(["GET"])
def list_rules(request):

    rules = RuleEngine.objects.filter(deleted=False).order_by("-created_at").all()

    # Return only id and rule_name
    rules_data = [
        {"id": rule.id, "rule_name": rule.rule_name}
        for rule in rules
    ]

    return Response(rules_data)


# API 5: Rule Details

@api_view(["GET","DELETE"])
def rule_details(request, rule_id):
    if request.method == "DELETE":
        try:
            rule = RuleEngine.objects.get(id=rule_id)
            rule.deleted = True
            rule.save()
            logger.info("Rule %s (%r) soft-deleted", rule_id, rule.rule_name,
                        extra={"event_name": "rule_deleted", "rule_engine_id": rule_id,
                               "rule_name": rule.rule_name})
            return Response(
                {"message": "Rule deleted successfully"},
                status=status.HTTP_200_OK
            )
        except RuleEngine.DoesNotExist:
            logger.warning("delete rule: rule %s not found", rule_id,
                           extra={"event_name": "rule_not_found", "rule_engine_id": rule_id})
            return Response(
                {"error": "Rule not found"},
                status=status.HTTP_404_NOT_FOUND
            )
        
    if request.method == "GET":
        rule = RuleEngine.objects.get(id=rule_id)

        steps = RuleList.objects.filter(
            rule_engine=rule
        )

        steps_serializer = RuleListSerializer(
            steps,
            many=True
        )

        # Ensure edges have IDs
        reactflow_json = rule.reactflow_json
        edges = reactflow_json.get("edges", [])
        for i, edge in enumerate(edges):
            if "id" not in edge:
                edge["id"] = f"edge-{i+1}"

        return Response({
            "rule_engine": rule.rule_name,
            "reactflow_json": reactflow_json,
            "steps": steps_serializer.data
        })



class Echo:
    """A minimal file-like wrapper that just returns the value."""
    def write(self, value):
        return value

def _parse_date(value: str | None):
    if not value:
        return None
    try:
        if len(value) == 10:
            # YYYY-MM-DD
            return datetime.strptime(value, "%Y-%m-%d")
        # ISO-like datetime string
        return datetime.fromisoformat(value)
    except ValueError:
        return None

def export_claims_csv(request):
    if request.method != "GET":
        logger.warning("export_claims_csv: method %s not allowed", request.method,
                       extra={"event_name": "method_not_allowed"})
        return HttpResponseBadRequest("Only GET allowed.")

    start = _parse_date(request.GET.get("start"))
    end = _parse_date(request.GET.get("end"))
    rule_name = request.GET.get("rule_name")
    rule_engine_id = request.GET.get("rule_engine_id")
    qs = ClaimsData.objects.all().only(
        "claims_id", "processed_date", "rule_name", "manual", "status", "decision"
    )

    if rule_name:
        qs = qs.filter(rule_name__iexact=rule_name)
    if start:
        qs = qs.filter(processed_date__gte=start)
    if rule_engine_id:
        qs = qs.filter(rule_engine_id=rule_engine_id)

    headers = ["claims_id", "processed_date", "rule_name", "manual", "status", "decision"]
    pseudo_buffer = Echo()
    writer = csv.writer(pseudo_buffer)

    def row_iter():
        yield writer.writerow(headers)
        for row in qs.order_by("processed_date").iterator(chunk_size=2000):
            yield writer.writerow([
                row.claims_id,
                row.processed_date.isoformat() if row.processed_date else "",
                row.rule_name,
                "TRUE" if row.manual else "FALSE",
                row.status,
                row.decision,
            ])

    filename = f"claims_export_{timezone.now().strftime('%Y%m%d_%H%M%S')}.csv"
    logger.info("Claims export started: file=%s rule_name=%r rule_engine_id=%s start=%s",
                filename, rule_name, rule_engine_id, start,
                extra={"event_name": "claims_export_started", "export_file": filename})
    resp = StreamingHttpResponse(row_iter(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp



from .models import ScheduledJob


# ─────────────────────────────────────────────
# GET  /scheduler/jobs/        → list all jobs
# POST /scheduler/jobs/        → create a job
# ─────────────────────────────────────────────

@api_view(["GET", "POST"])
def scheduled_jobs(request):

    if request.method == "GET":
        return _list_jobs(request)

    if request.method == "POST":
        return _create_job(request)

def _fetch_schedule(job):
    schedule = None
    if job.schedule_config.get("type") == "interval":
        schedule = f"Every {job.interval} {job.unit}"
    elif job.schedule_config.get("type") == "weekly":
        schedule = f"Every Week on {job.schedule_config.get('days', 'Monday')} at {job.schedule_config.get('time', '00:00')}"
    elif job.schedule_config.get("type") == "daily":
        schedule = f"Daily at {job.schedule_config.get('time', '00:00')}"
    elif job.schedule_config.get("type") == "once":
        schedule = f"Run Once at {job.schedule_config.get('date').split("T")[0] +\
                                   " " + job.schedule_config.get('date').split("T")[1]}"
    return schedule

def _list_jobs(request):
    jobs = ScheduledJob.objects.all()

    data = [
        {
            "id":         job.id,
            "rule_name":  job.rule_name,
            "rule_id":    job.rule_id,
            "interval":   job.interval,
            "unit":       job.unit,
            # "schedule":   _fetch_schedule(job),# human-readable
            "is_active":  job.is_active,
            "created_at": _utc_isoformat(job.created_at),
            "updated_at": _utc_isoformat(job.updated_at),
            "combinations": job.combinations,
            "schedule_config": job.schedule_config,
            "job_name": job.job_name,
        }
        for job in jobs
    ]

    return Response({
            "count":   len(data),
            "results": data,
        }, status=status.HTTP_200_OK)

def _create_job(request):
    #rule_name = request.data.get("rule_name", "").strip()
    rule_id  = int(request.data.get("rule_id"))
    interval  = request.data.get("interval")
    unit      = request.data.get("unit", "seconds")
    is_active = request.data.get("is_active", True)
    combinations = request.data.get("combinations", None)
    schedule_config = request.data.get("schedule_config", None)
    job_name = request.data.get("job_name", "").strip()
    # ── Validation ──────────────────────────────────────────────────────────
    existing_job = ScheduledJob.objects.filter(job_name=job_name).first()
    if existing_job:
        logger.warning("create job rejected: job_name %r already exists", job_name,
                       extra={"event_name": "validation_failed"})
        return Response({"error": "Job Name already exists"}, status=status.HTTP_400_BAD_REQUEST)
    if schedule_config.get("type") == "interval" and interval is None:
        logger.warning("create job rejected: interval is required", extra={"event_name": "validation_failed"})
        return Response({"error": "interval is required"}, status=status.HTTP_400_BAD_REQUEST)

    try:
        if interval:
            interval = int(interval)
            if interval <= 0:
                raise ValueError
    except (ValueError, TypeError):
        logger.warning("create job rejected: invalid interval %r", interval,
                       extra={"event_name": "validation_failed"})
        return Response({"error": "interval must be a positive integer"}, status=status.HTTP_400_BAD_REQUEST)

    if unit not in ("seconds", "minutes", "hours"):
        logger.warning("create job rejected: invalid unit %r", unit, extra={"event_name": "validation_failed"})
        return Response({"error": "unit must be one of: seconds, minutes, hours"}, status=status.HTTP_400_BAD_REQUEST)

    # ── Upsert (update if rule_name exists, create if not) ──────────────────
    rule_name = RuleEngine.objects.filter(id=rule_id).values_list("rule_name", flat=True).first()
    job, created = ScheduledJob.objects.update_or_create(
        rule_name=rule_name,
        job_name = job_name,
        defaults={
            "rule_id":   rule_id,
            "interval":  interval,
            "unit":      unit,
            "is_active": is_active,
            "combinations": combinations,  # ← ADD THIS
            "schedule_config": schedule_config, 
        },
    )

    logger.info("Scheduled job %s: id=%s name=%r rule=%r", "created" if created else "updated",
                job.id, job_name, rule_name,
                extra={"event_name": "job_saved", "rule_engine_id": rule_id, "rule_name": rule_name,
                       "job_id": job.id, "success": True})
    return Response({
            "message":   "Job created" if created else "Job updated",
            "id":        job.id,
            "rule_name": job.rule_name,
            "interval":  job.interval,
            "unit":      job.unit,
            "schedule":  f"every {job.interval} {job.unit}",
            "is_active": job.is_active,
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


# ─────────────────────────────────────────────
# PATCH /scheduler/jobs/<id>/toggle/  → pause / resume
# DELETE /scheduler/jobs/<id>/        → remove a job
# ─────────────────────────────────────────────

@api_view(["PATCH"])
def toggle_job(request, job_id):
    try:
        job = ScheduledJob.objects.get(id=job_id)
    except ScheduledJob.DoesNotExist:
        logger.warning("toggle job: job %s not found", job_id,
                       extra={"event_name": "job_not_found", "job_id": job_id})
        return Response(
            {"error": f"Job {job_id} not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    job.is_active = not job.is_active
    job.save(update_fields=["is_active", "updated_at"])
    logger.info("Job %s %s", job_id, "resumed" if job.is_active else "paused",
                extra={"event_name": "job_toggled", "job_id": job_id, "is_active": job.is_active})
    # load_active_jobs()  # Sync changes to the scheduler immediately
    return Response({
            "message":   "Job resumed" if job.is_active else "Job paused",
            "id":        job.id,
            "rule_name": job.rule_name,
            "is_active": job.is_active,
        }, status=status.HTTP_200_OK)


@api_view(["DELETE"])
def delete_job(request, job_id):
    try:
        job = ScheduledJob.objects.get(id=job_id)
    except ScheduledJob.DoesNotExist:
        logger.warning("delete job: job %s not found", job_id,
                       extra={"event_name": "job_not_found", "job_id": job_id})
        return Response({"error": f"Job {job_id} not found"}, status=status.HTTP_404_NOT_FOUND)

    rule_name = job.rule_name
    job.delete()
    logger.info("Job %s (%r) deleted", job_id, rule_name,
                extra={"event_name": "job_deleted", "job_id": job_id, "rule_name": rule_name})

    return Response({"message": f"Job '{rule_name}' deleted"}, status=status.HTTP_200_OK)


from .registry import FUNCTION_REGISTRY, sync_registry_to_db

@api_view(["POST"])
def refresh_functions(request):
    from django.db import transaction

    with transaction.atomic():
        ParamModel.objects.all().delete()
        RuleLogic.objects.all().delete()

    sync_registry_to_db()
    logger.info("Function registry refreshed: %s function(s)", len(FUNCTION_REGISTRY),
                extra={"event_name": "functions_refreshed", "function_count": len(FUNCTION_REGISTRY)})

    return Response({"message": f"Refreshed {len(FUNCTION_REGISTRY)} function(s)."}, status=status.HTTP_200_OK)
