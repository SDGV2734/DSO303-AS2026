"""Notify on transcript uploads and publish low-cardinality telemetry."""
import datetime as dt
import json
import os
from urllib.parse import unquote_plus


def client(service):
    import boto3
    from botocore.config import Config

    return boto3.client(service, endpoint_url=os.getenv("AWS_ENDPOINT_URL"),
                        config=Config(connect_timeout=2, read_timeout=4,
                                      retries={"max_attempts": 0}))


def elapsed_seconds(event_time):
    if not event_time:
        return None
    try:
        posted = dt.datetime.fromisoformat(event_time.replace("Z", "+00:00"))
        return max(0, (dt.datetime.now(dt.timezone.utc) - posted).total_seconds())
    except (ValueError, TypeError, AttributeError):
        return None


def handler(event, context):
    processed = []
    metrics = []
    request_id = getattr(context, "aws_request_id", None)
    trace = os.getenv("_X_AMZN_TRACE_ID", "")
    trace_id = next((part[5:] for part in trace.split(";") if part.startswith("Root=")), None)
    for record in event.get("Records", []):
        s3 = record.get("s3", {})
        obj = s3.get("object", {})
        key = unquote_plus(obj.get("key", ""))
        if not key.startswith("transcripts/"):
            continue
        folder = key.split("/")[1]
        faculty = folder if folder in {"science", "engineering", "arts"} else "other"
        info = {"event": record.get("eventName"), "bucket": s3.get("bucket", {}).get("name"),
                "key": key, "size": obj.get("size"), "readable": False,
                "faculty": faculty, "request_id": request_id, "trace_id": trace_id}
        try:
            client("s3").head_object(Bucket=info["bucket"], Key=key)
            info["readable"] = True
        except Exception as exc:
            info["read_error"] = type(exc).__name__
        print("USMS_NOTIFY " + json.dumps(info, sort_keys=True))
        processed.append(key)
        metrics.extend([
            {"MetricName": "TranscriptsProcessed", "Unit": "Count", "Value": 1},
            {"MetricName": "TranscriptsProcessed", "Unit": "Count", "Value": 1,
             "Dimensions": [{"Name": "Faculty", "Value": faculty}]},
        ])
        lag = elapsed_seconds(record.get("eventTime"))
        if lag is not None:
            metrics.append({"MetricName": "TranscriptLagSeconds", "Unit": "Seconds", "Value": lag,
                            "Dimensions": [{"Name": "Stage", "Value": "notify"}]})
    for offset in range(0, len(metrics), 100):
        try:
            client("cloudwatch").put_metric_data(Namespace="USMS/Application",
                                                MetricData=metrics[offset:offset + 100])
        except Exception as exc:
            print("USMS_TELEMETRY_ERROR " + json.dumps({"type": type(exc).__name__, "request_id": request_id}))
    print("USMS_SUMMARY " + json.dumps({"processed": len(processed), "keys": processed,
                                        "request_id": request_id, "trace_id": trace_id}))
    return {"processed": len(processed), "keys": processed}
