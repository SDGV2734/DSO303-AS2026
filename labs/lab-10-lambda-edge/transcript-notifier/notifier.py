"""Regional S3 upload notifier; stdout is the hand-off to the future SNS lab."""
import json
import os
import urllib.parse

BUCKET_HINT = os.environ.get("USMS_BUCKET", "usms-student-data")
CHANNEL = os.environ.get("USMS_NOTIFY_CHANNEL", "stdout")

def describe(record):
    s3 = record.get("s3", {})
    return {"event": record.get("eventName"),
            "bucket": s3.get("bucket", {}).get("name"),
            "key": urllib.parse.unquote_plus(s3.get("object", {}).get("key", "")),
            "size": s3.get("object", {}).get("size")}

def notify(payload):
    print("USMS_NOTIFY " + json.dumps(payload, sort_keys=True))

def handler(event, context):
    records = event.get("Records", [])
    print("usms-transcript-notifier: %d record(s), channel=%s, bucket_hint=%s"
          % (len(records), CHANNEL, BUCKET_HINT))
    processed = []
    for record in records:
        info = describe(record)
        if not info["key"].startswith("transcripts/"):
            print("skipping non-transcript object: %s" % info["key"])
            continue
        info["readable"] = False
        try:
            import boto3
            from botocore.config import Config
            # Explicit local endpoint is injected into this regional function only.
            client = boto3.client("s3", endpoint_url=os.environ.get("AWS_ENDPOINT_URL"),
                                  config=Config(connect_timeout=2, read_timeout=3,
                                                retries={"max_attempts": 0}))
            client.head_object(Bucket=info["bucket"], Key=info["key"])
            info["readable"] = True
        except Exception as exc:
            info["read_error"] = type(exc).__name__
        notify(info)
        processed.append(info["key"])
    return {"processed": len(processed), "keys": processed}
