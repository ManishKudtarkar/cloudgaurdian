"""
FinOps routes for CloudGuardian AI.

GET /api/v1/finops/cost-analysis     – Cloud cost breakdown and trends
GET /api/v1/finops/recommendations   – AI-generated cost optimization recommendations

Forwards to the FinOps Service on port 8005.
"""

from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.auth.dependencies import TokenData, get_current_user

router = APIRouter(prefix="/finops", tags=["FinOps"])

FINOPS_SERVICE_URL = "http://localhost:8005"
_HTTP_TIMEOUT = 10.0


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class ServiceCost(BaseModel):
    service_id: str
    service_name: str
    current_period_usd: float
    previous_period_usd: float
    change_percent: float
    top_cost_driver: str


class CostTrendPoint(BaseModel):
    date: str
    total_usd: float
    compute_usd: float
    storage_usd: float
    network_usd: float
    other_usd: float


class CostAnalysisResponse(BaseModel):
    period: str
    currency: str
    total_current_usd: float
    total_previous_usd: float
    overall_change_percent: float
    by_service: list[ServiceCost]
    trend: list[CostTrendPoint]
    generated_at: str


class CostRecommendation(BaseModel):
    recommendation_id: str
    category: str
    title: str
    description: str
    estimated_monthly_savings_usd: float
    effort: str     # "low" | "medium" | "high"
    priority: str   # "critical" | "high" | "medium" | "low"
    affected_resource: str
    action: str


class RecommendationsResponse(BaseModel):
    total_potential_savings_usd: float
    recommendations: list[CostRecommendation]
    generated_at: str


# ---------------------------------------------------------------------------
# Mock generators
# ---------------------------------------------------------------------------

def _mock_cost_analysis(period: str) -> CostAnalysisResponse:
    services = [
        ("svc_ec2",   "EC2 Compute",    1240.50, 1100.20, "On-demand instances"),
        ("svc_rds",   "RDS Database",    540.30,  530.10, "Multi-AZ deployment"),
        ("svc_s3",    "S3 Storage",      120.40,  115.00, "Standard storage class"),
        ("svc_eks",   "EKS Cluster",     380.60,  350.00, "Worker node hours"),
        ("svc_nat",   "NAT Gateway",      90.20,   88.40, "Data transfer"),
    ]
    by_service = [
        ServiceCost(
            service_id=sid,
            service_name=name,
            current_period_usd=curr,
            previous_period_usd=prev,
            change_percent=round(((curr - prev) / prev) * 100, 1),
            top_cost_driver=driver,
        )
        for sid, name, curr, prev, driver in services
    ]
    total_curr  = sum(s.current_period_usd  for s in by_service)
    total_prev  = sum(s.previous_period_usd for s in by_service)
    trend = [
        CostTrendPoint(
            date=f"2024-0{i+1}-01",
            total_usd=round(total_curr * random.uniform(0.88, 1.05), 2),
            compute_usd=round(1240 * random.uniform(0.9, 1.1), 2),
            storage_usd=round(120  * random.uniform(0.95, 1.05), 2),
            network_usd=round(90   * random.uniform(0.9, 1.1), 2),
            other_usd=round(50     * random.uniform(0.8, 1.2), 2),
        )
        for i in range(6)
    ]
    return CostAnalysisResponse(
        period=period,
        currency="USD",
        total_current_usd=round(total_curr, 2),
        total_previous_usd=round(total_prev, 2),
        overall_change_percent=round(((total_curr - total_prev) / total_prev) * 100, 1),
        by_service=by_service,
        trend=trend,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


def _mock_recommendations() -> RecommendationsResponse:
    recs = [
        CostRecommendation(
            recommendation_id="rec_001",
            category="Compute",
            title="Convert on-demand EC2 to Reserved Instances",
            description="12 EC2 instances running continuously qualify for 1-year Reserved Instance pricing, saving ~38%.",
            estimated_monthly_savings_usd=471.79,
            effort="low",
            priority="high",
            affected_resource="ec2/i-0abc123 (and 11 others)",
            action="Purchase Reserved Instances via AWS Console or run the provided Terraform module.",
        ),
        CostRecommendation(
            recommendation_id="rec_002",
            category="Storage",
            title="Transition infrequently accessed S3 objects to S3-IA",
            description="62 GB of S3 objects not accessed in 90+ days can be moved to S3 Infrequent Access tier.",
            estimated_monthly_savings_usd=38.44,
            effort="low",
            priority="medium",
            affected_resource="s3://cloudguardian-ai-data",
            action="Enable S3 Lifecycle policy to transition objects after 90 days.",
        ),
        CostRecommendation(
            recommendation_id="rec_003",
            category="Compute",
            title="Right-size over-provisioned RDS instance",
            description="db.r5.xlarge is at <15% CPU utilisation. Downsize to db.r5.large saves ~$270/month.",
            estimated_monthly_savings_usd=270.00,
            effort="medium",
            priority="high",
            affected_resource="rds/cloudguardian-prod-postgres",
            action="Schedule a maintenance window and modify the instance class.",
        ),
        CostRecommendation(
            recommendation_id="rec_004",
            category="Network",
            title="Replace NAT Gateway with VPC Endpoints for S3/DynamoDB",
            description="~40% of NAT Gateway traffic goes to S3. VPC Endpoints eliminate this cost.",
            estimated_monthly_savings_usd=36.08,
            effort="low",
            priority="medium",
            affected_resource="nat-gateway/nat-0def456",
            action="Create S3 Gateway VPC Endpoint in each private subnet.",
        ),
    ]
    return RecommendationsResponse(
        total_potential_savings_usd=round(sum(r.estimated_monthly_savings_usd for r in recs), 2),
        recommendations=recs,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/cost-analysis",
    response_model=CostAnalysisResponse,
    summary="Get cloud cost breakdown and trend analysis",
)
async def get_cost_analysis(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    period: str = Query(default="30d", description="Analysis period: 7d, 30d, 90d, 365d"),
) -> CostAnalysisResponse:
    valid_periods = {"7d", "30d", "90d", "365d"}
    if period not in valid_periods:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail=f"Invalid period. Valid: {sorted(valid_periods)}")

    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(
                f"{FINOPS_SERVICE_URL}/cost-analysis",
                params={"period": period},
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return CostAnalysisResponse(**resp.json())
    except httpx.HTTPError:
        return _mock_cost_analysis(period)


@router.get(
    "/recommendations",
    response_model=RecommendationsResponse,
    summary="Get AI-generated cloud cost optimisation recommendations",
)
async def get_recommendations(
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> RecommendationsResponse:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(
                f"{FINOPS_SERVICE_URL}/recommendations",
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return RecommendationsResponse(**resp.json())
    except httpx.HTTPError:
        return _mock_recommendations()
