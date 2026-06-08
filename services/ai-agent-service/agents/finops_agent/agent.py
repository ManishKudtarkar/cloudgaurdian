"""
FinOps Agent
Analyses cloud cost data, detects waste, and provides optimisation recommendations.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

try:
    import boto3
    _BOTO3_AVAILABLE = True
except ImportError:
    _BOTO3_AVAILABLE = False


class FinOpsAgent:
    def __init__(self, memory=None):
        self.memory = memory
        self._ce_client = None
        if _BOTO3_AVAILABLE and os.getenv("AWS_ACCESS_KEY_ID"):
            try:
                self._ce_client = boto3.client(
                    "ce",
                    region_name=os.getenv("AWS_REGION", "ap-south-1"),
                )
            except Exception as exc:
                logger.warning("Could not initialise AWS Cost Explorer: %s", exc)

    async def get_insights(self) -> dict[str, Any]:
        """Return cost analysis and optimisation recommendations."""
        cost_data = await self._fetch_cost_data()
        recommendations = self._generate_recommendations(cost_data)

        return {
            "cost_analysis": cost_data,
            "recommendations": recommendations,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    async def _fetch_cost_data(self) -> dict[str, Any]:
        if self._ce_client:
            try:
                return self._fetch_aws_cost_data()
            except Exception as exc:
                logger.warning("AWS Cost Explorer fetch failed: %s", exc)

        # Simulated cost data for development
        return {
            "monthly_cost": 2450.00,
            "projected_cost": 2780.00,
            "currency": "USD",
            "breakdown": {
                "EC2": 980.00,
                "RDS": 420.00,
                "EKS": 340.00,
                "S3": 85.00,
                "CloudFront": 65.00,
                "Data Transfer": 320.00,
                "Other": 240.00,
            },
            "trend": "increasing",
            "change_percent": 13.5,
        }

    def _fetch_aws_cost_data(self) -> dict[str, Any]:
        from datetime import timedelta
        import datetime as dt

        end = dt.date.today()
        start = end - timedelta(days=30)

        response = self._ce_client.get_cost_and_usage(
            TimePeriod={"Start": start.isoformat(), "End": end.isoformat()},
            Granularity="MONTHLY",
            Metrics=["BlendedCost"],
            GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
        )

        breakdown = {}
        total = 0.0
        for result in response.get("ResultsByTime", []):
            for group in result.get("Groups", []):
                service = group["Keys"][0]
                amount = float(group["Metrics"]["BlendedCost"]["Amount"])
                breakdown[service] = round(amount, 2)
                total += amount

        return {
            "monthly_cost": round(total, 2),
            "projected_cost": round(total * 1.1, 2),
            "currency": "USD",
            "breakdown": breakdown,
        }

    @staticmethod
    def _generate_recommendations(cost_data: dict) -> list[dict[str, Any]]:
        recommendations = []
        breakdown = cost_data.get("breakdown", {})

        ec2_cost = breakdown.get("EC2", 0)
        if ec2_cost > 500:
            recommendations.append({
                "service": "EC2",
                "recommendation": "Right-size oversized instances. Consider t3.medium → t3.small for non-production.",
                "estimated_savings": round(ec2_cost * 0.20, 2),
                "risk": "low",
                "priority": "high",
            })

        rds_cost = breakdown.get("RDS", 0)
        if rds_cost > 200:
            recommendations.append({
                "service": "RDS",
                "recommendation": "Use Reserved Instances for stable workloads — up to 40% savings.",
                "estimated_savings": round(rds_cost * 0.35, 2),
                "risk": "low",
                "priority": "high",
            })

        s3_cost = breakdown.get("S3", 0)
        if s3_cost > 50:
            recommendations.append({
                "service": "S3",
                "recommendation": "Enable S3 Intelligent-Tiering for infrequently accessed objects.",
                "estimated_savings": round(s3_cost * 0.30, 2),
                "risk": "low",
                "priority": "medium",
            })

        if cost_data.get("trend") == "increasing":
            recommendations.append({
                "service": "General",
                "recommendation": "Set up AWS Budgets alerts at 80% and 100% thresholds to prevent cost overruns.",
                "estimated_savings": 0,
                "risk": "none",
                "priority": "medium",
            })

        return recommendations
