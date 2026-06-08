"""
CloudWatchCollector — collects EC2 and RDS metrics from AWS CloudWatch.

Uses boto3 with configurable AWS credentials / region.
All public methods return a list[dict] ready for MetricProcessor.
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger("telemetry-service.cloudwatch_collector")

# Default look-back window for metric queries
_DEFAULT_PERIOD = int(os.getenv("CW_PERIOD_SECONDS", "300"))   # 5 min
_DEFAULT_LOOKBACK = int(os.getenv("CW_LOOKBACK_MINUTES", "10"))


class CloudWatchCollector:
    """
    Collects CPU, memory, network, and storage metrics from AWS CloudWatch.

    Parameters
    ----------
    region_name : str
        AWS region (default: ``AWS_REGION`` env var, fallback ``us-east-1``).
    aws_access_key_id : str | None
        Explicit AWS access key.  Falls back to env / IAM role if omitted.
    aws_secret_access_key : str | None
        Explicit AWS secret key.  Falls back to env / IAM role if omitted.
    period : int
        CloudWatch aggregation period in seconds.
    lookback_minutes : int
        How far back in time to query.
    """

    def __init__(
        self,
        region_name: str | None = None,
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
        period: int = _DEFAULT_PERIOD,
        lookback_minutes: int = _DEFAULT_LOOKBACK,
    ) -> None:
        self._region = region_name or os.getenv("AWS_REGION", "us-east-1")
        self._period = period
        self._lookback_minutes = lookback_minutes

        session_kwargs: dict[str, Any] = {"region_name": self._region}
        if aws_access_key_id:
            session_kwargs["aws_access_key_id"] = aws_access_key_id
        if aws_secret_access_key:
            session_kwargs["aws_secret_access_key"] = aws_secret_access_key

        self._session = boto3.Session(**session_kwargs)
        self._cw = self._session.client("cloudwatch")
        self._ec2 = self._session.client("ec2")
        self._rds = self._session.client("rds")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _time_range(self) -> tuple[datetime, datetime]:
        """Return (start_time, end_time) for CloudWatch queries."""
        end = datetime.now(timezone.utc)
        start = end - timedelta(minutes=self._lookback_minutes)
        return start, end

    def _get_metric_statistics(
        self,
        namespace: str,
        metric_name: str,
        dimensions: list[dict[str, str]],
        statistics: list[str] | None = None,
        unit: str | None = None,
    ) -> list[dict[str, Any]]:
        """Wrapper around CloudWatch get_metric_statistics."""
        start, end = self._time_range()
        kwargs: dict[str, Any] = {
            "Namespace": namespace,
            "MetricName": metric_name,
            "Dimensions": dimensions,
            "StartTime": start,
            "EndTime": end,
            "Period": self._period,
            "Statistics": statistics or ["Average", "Maximum", "Minimum"],
        }
        if unit:
            kwargs["Unit"] = unit

        response = self._cw.get_metric_statistics(**kwargs)
        return sorted(response.get("Datapoints", []), key=lambda d: d["Timestamp"])

    def _list_ec2_instances(self) -> list[dict[str, Any]]:
        """Return a list of running EC2 instance dicts."""
        instances: list[dict[str, Any]] = []
        paginator = self._ec2.get_paginator("describe_instances")
        for page in paginator.paginate(
            Filters=[{"Name": "instance-state-name", "Values": ["running"]}]
        ):
            for reservation in page["Reservations"]:
                for instance in reservation["Instances"]:
                    name = next(
                        (tag["Value"] for tag in instance.get("Tags", [])
                         if tag["Key"] == "Name"),
                        instance["InstanceId"],
                    )
                    instances.append({
                        "instance_id": instance["InstanceId"],
                        "instance_type": instance.get("InstanceType", "unknown"),
                        "availability_zone": instance.get("Placement", {}).get(
                            "AvailabilityZone", "unknown"
                        ),
                        "name": name,
                    })
        return instances

    # ------------------------------------------------------------------
    # Public: EC2
    # ------------------------------------------------------------------

    def collect_ec2_metrics(
        self, instance_ids: list[str] | None = None
    ) -> list[dict[str, Any]]:
        """
        Collect CPU, network, and disk I/O metrics for EC2 instances.

        Parameters
        ----------
        instance_ids : list[str] | None
            Specific instance IDs.  Discovers all running instances if None.

        Returns
        -------
        list[dict]
            One dict per instance with aggregated metric values.
        """
        results: list[dict[str, Any]] = []

        try:
            if instance_ids is None:
                instances = self._list_ec2_instances()
            else:
                instances = [{"instance_id": iid, "name": iid, "instance_type": "unknown",
                               "availability_zone": "unknown"} for iid in instance_ids]

            for inst in instances:
                iid = inst["instance_id"]
                dims = [{"Name": "InstanceId", "Value": iid}]

                metric_definitions = [
                    ("AWS/EC2", "CPUUtilization",       dims, None,     "Percent"),
                    ("AWS/EC2", "NetworkIn",            dims, None,     "Bytes"),
                    ("AWS/EC2", "NetworkOut",           dims, None,     "Bytes"),
                    ("AWS/EC2", "DiskReadOps",          dims, None,     "Count"),
                    ("AWS/EC2", "DiskWriteOps",         dims, None,     "Count"),
                    ("AWS/EC2", "DiskReadBytes",        dims, None,     "Bytes"),
                    ("AWS/EC2", "DiskWriteBytes",       dims, None,     "Bytes"),
                    ("AWS/EC2", "StatusCheckFailed",    dims, ["Sum"],  "Count"),
                ]

                aggregated: dict[str, Any] = {}
                for ns, metric_name, dimensions, stats, unit in metric_definitions:
                    try:
                        datapoints = self._get_metric_statistics(
                            ns, metric_name, dimensions,
                            statistics=stats,
                            unit=unit,
                        )
                        if datapoints:
                            latest = datapoints[-1]
                            key = metric_name.lower()
                            if stats and "Sum" in stats:
                                aggregated[key] = latest.get("Sum", 0)
                            else:
                                aggregated[f"{key}_avg"] = latest.get("Average", 0)
                                aggregated[f"{key}_max"] = latest.get("Maximum", 0)
                    except (ClientError, BotoCoreError) as exc:
                        logger.warning("Failed to get %s for %s: %s", metric_name, iid, exc)

                results.append({
                    "source": "aws",
                    "resource_type": "ec2_instance",
                    "instance_id": iid,
                    "instance_type": inst["instance_type"],
                    "availability_zone": inst["availability_zone"],
                    "name": inst["name"],
                    "region": self._region,
                    "data": aggregated,
                    "period_seconds": self._period,
                    "collection_timestamp": datetime.now(timezone.utc).isoformat(),
                })

        except (ClientError, BotoCoreError) as exc:
            logger.error("AWS error collecting EC2 metrics: %s", exc)
        except Exception as exc:
            logger.exception("Unexpected error collecting EC2 metrics: %s", exc)

        return results

    # ------------------------------------------------------------------
    # Public: RDS
    # ------------------------------------------------------------------

    def collect_rds_metrics(
        self, db_instance_ids: list[str] | None = None
    ) -> list[dict[str, Any]]:
        """
        Collect CPU, connections, latency, IOPS, and free storage for RDS instances.

        Parameters
        ----------
        db_instance_ids : list[str] | None
            Specific DB instance identifiers.  Discovers all if None.

        Returns
        -------
        list[dict]
            One dict per DB instance with aggregated metric values.
        """
        results: list[dict[str, Any]] = []

        try:
            if db_instance_ids is None:
                paginator = self._rds.get_paginator("describe_db_instances")
                db_instances = []
                for page in paginator.paginate():
                    for db in page["DBInstances"]:
                        db_instances.append({
                            "db_instance_identifier": db["DBInstanceIdentifier"],
                            "db_engine": db.get("Engine", "unknown"),
                            "db_instance_class": db.get("DBInstanceClass", "unknown"),
                            "availability_zone": db.get("AvailabilityZone", "unknown"),
                            "multi_az": db.get("MultiAZ", False),
                            "status": db.get("DBInstanceStatus", "unknown"),
                        })
            else:
                db_instances = [
                    {"db_instance_identifier": dbid, "db_engine": "unknown",
                     "db_instance_class": "unknown", "availability_zone": "unknown",
                     "multi_az": False, "status": "unknown"}
                    for dbid in db_instance_ids
                ]

            for db in db_instances:
                dbid = db["db_instance_identifier"]
                dims = [{"Name": "DBInstanceIdentifier", "Value": dbid}]

                metric_definitions = [
                    ("AWS/RDS", "CPUUtilization",        dims, None,     "Percent"),
                    ("AWS/RDS", "DatabaseConnections",   dims, None,     "Count"),
                    ("AWS/RDS", "FreeStorageSpace",      dims, None,     "Bytes"),
                    ("AWS/RDS", "FreeableMemory",        dims, None,     "Bytes"),
                    ("AWS/RDS", "ReadLatency",           dims, None,     "Seconds"),
                    ("AWS/RDS", "WriteLatency",          dims, None,     "Seconds"),
                    ("AWS/RDS", "ReadIOPS",              dims, None,     "Count/Second"),
                    ("AWS/RDS", "WriteIOPS",             dims, None,     "Count/Second"),
                    ("AWS/RDS", "NetworkReceiveThroughput", dims, None,  "Bytes/Second"),
                    ("AWS/RDS", "NetworkTransmitThroughput", dims, None, "Bytes/Second"),
                ]

                aggregated: dict[str, Any] = {}
                for ns, metric_name, dimensions, stats, unit in metric_definitions:
                    try:
                        datapoints = self._get_metric_statistics(
                            ns, metric_name, dimensions,
                            statistics=stats,
                            unit=unit,
                        )
                        if datapoints:
                            latest = datapoints[-1]
                            key = metric_name.lower()
                            aggregated[f"{key}_avg"] = latest.get("Average", 0)
                            aggregated[f"{key}_max"] = latest.get("Maximum", 0)
                    except (ClientError, BotoCoreError) as exc:
                        logger.warning("Failed to get %s for %s: %s", metric_name, dbid, exc)

                results.append({
                    "source": "aws",
                    "resource_type": "rds_instance",
                    "db_instance_identifier": dbid,
                    "db_engine": db["db_engine"],
                    "db_instance_class": db["db_instance_class"],
                    "availability_zone": db["availability_zone"],
                    "multi_az": db["multi_az"],
                    "status": db["status"],
                    "region": self._region,
                    "data": aggregated,
                    "period_seconds": self._period,
                    "collection_timestamp": datetime.now(timezone.utc).isoformat(),
                })

        except (ClientError, BotoCoreError) as exc:
            logger.error("AWS error collecting RDS metrics: %s", exc)
        except Exception as exc:
            logger.exception("Unexpected error collecting RDS metrics: %s", exc)

        return results
