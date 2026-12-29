"""
Service registry for API contracts and runtime cost guardrails.
"""

from dataclasses import dataclass
from threading import Lock
from typing import Dict, List, Optional


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int
    backoff: str = "exponential"


@dataclass(frozen=True)
class CostPolicy:
    billable: bool
    unit: str
    unit_cost_usd: float
    monthly_budget_usd: float

    def estimate(self, units: float) -> float:
        if units <= 0:
            return 0.0
        return round(units * self.unit_cost_usd, 6)


@dataclass(frozen=True)
class ServiceContract:
    service_name: str
    owner: str
    tier: str
    module_path: str
    auth_mode: str
    required_env: List[str]
    timeout_s: int
    retry_policy: RetryPolicy
    cost_policy: CostPolicy
    base_url: Optional[str] = None


@dataclass(frozen=True)
class BudgetEvent:
    service_name: str
    tier: str
    units: float
    estimated_cost_usd: float
    cumulative_cost_usd: float
    budget_usd: float
    budget_remaining_usd: float
    budget_utilization_pct: float
    status: str
    blocked: bool

    def to_dict(self) -> Dict[str, object]:
        return {
            "service_name": self.service_name,
            "tier": self.tier,
            "units": self.units,
            "estimated_cost_usd": self.estimated_cost_usd,
            "cumulative_cost_usd": self.cumulative_cost_usd,
            "budget_usd": self.budget_usd,
            "budget_remaining_usd": self.budget_remaining_usd,
            "budget_utilization_pct": self.budget_utilization_pct,
            "status": self.status,
            "blocked": self.blocked,
        }


class BudgetLimitExceeded(RuntimeError):
    """Raised when hard-stop budget guardrail blocks a service call."""

    def __init__(self, message: str, event: BudgetEvent):
        super().__init__(message)
        self.event = event


def _budget_status(utilization_pct: float) -> str:
    if utilization_pct >= 100.0:
        return "hard_stop"
    if utilization_pct >= 90.0:
        return "critical"
    if utilization_pct >= 75.0:
        return "warning"
    return "ok"


def _is_blocked(tier: str, status: str) -> bool:
    # Guardrail policy from cost_model.yaml:
    # disable tier_2 services at hard stop; keep tier_0 service enabled.
    return status == "hard_stop" and tier == "tier_2"


class ServiceBudgetManager:
    """Tracks cumulative service spend and enforces guardrails."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._spend_by_service: Dict[str, float] = {}

    def reset(self, service_name: Optional[str] = None) -> None:
        with self._lock:
            if service_name:
                self._spend_by_service.pop(service_name, None)
            else:
                self._spend_by_service.clear()

    def record_usage(
        self,
        service_name: str,
        units: float = 1.0,
        contract_override: Optional[ServiceContract] = None,
    ) -> BudgetEvent:
        contract = contract_override or get_service_contract(service_name)
        estimated = contract.cost_policy.estimate(units)
        budget = contract.cost_policy.monthly_budget_usd

        with self._lock:
            previous = self._spend_by_service.get(service_name, 0.0)
            cumulative = round(previous + estimated, 6)
            self._spend_by_service[service_name] = cumulative

        utilization = 0.0 if budget <= 0 else round((cumulative / budget) * 100.0, 2)
        status = _budget_status(utilization)
        blocked = _is_blocked(contract.tier, status)
        remaining = max(0.0, round(budget - cumulative, 6))

        return BudgetEvent(
            service_name=service_name,
            tier=contract.tier,
            units=units,
            estimated_cost_usd=estimated,
            cumulative_cost_usd=cumulative,
            budget_usd=budget,
            budget_remaining_usd=remaining,
            budget_utilization_pct=utilization,
            status=status,
            blocked=blocked,
        )

    def enforce(
        self,
        service_name: str,
        units: float = 1.0,
        contract_override: Optional[ServiceContract] = None,
    ) -> BudgetEvent:
        event = self.record_usage(service_name=service_name, units=units, contract_override=contract_override)
        if event.blocked:
            raise BudgetLimitExceeded(
                f"Budget hard-stop reached for {service_name} (tier={event.tier}).",
                event=event,
            )
        return event


SERVICE_REGISTRY: Dict[str, ServiceContract] = {
    "taskbus_postgres": ServiceContract(
        service_name="taskbus_postgres",
        owner="platform",
        tier="tier_0",
        module_path="postgres_mcp.py",
        auth_mode="connection_string",
        required_env=["POSTGRES_CONNECTION_STRING"],
        timeout_s=5,
        retry_policy=RetryPolicy(max_attempts=3),
        cost_policy=CostPolicy(
            billable=True,
            unit="vcpu_hour_plus_storage",
            unit_cost_usd=0.10,
            monthly_budget_usd=120.0,
        ),
    ),
    "google_search_console": ServiceContract(
        service_name="google_search_console",
        owner="seo-data",
        tier="tier_1",
        module_path="src/apis/google_search_console.py",
        auth_mode="oauth2_or_api_key",
        required_env=["GOOGLE_APPLICATION_CREDENTIALS", "GSC_SITE_URL"],
        timeout_s=30,
        retry_policy=RetryPolicy(max_attempts=4),
        cost_policy=CostPolicy(
            billable=False,
            unit="request",
            unit_cost_usd=0.0,
            monthly_budget_usd=0.0,
        ),
        base_url="https://www.googleapis.com/webmasters/v3",
    ),
    "google_analytics": ServiceContract(
        service_name="google_analytics",
        owner="seo-data",
        tier="tier_1",
        module_path="src/apis/google_analytics.py",
        auth_mode="oauth2_or_adc",
        required_env=["GA4_PROPERTY_ID"],
        timeout_s=30,
        retry_policy=RetryPolicy(max_attempts=4),
        cost_policy=CostPolicy(
            billable=False,
            unit="request",
            unit_cost_usd=0.0,
            monthly_budget_usd=0.0,
        ),
        base_url="https://analyticsdata.googleapis.com/v1beta",
    ),
    "google_custom_search": ServiceContract(
        service_name="google_custom_search",
        owner="seo-data",
        tier="tier_1",
        module_path="src/apis/google_custom_search.py",
        auth_mode="api_key",
        required_env=["GOOGLE_API_KEY", "GOOGLE_CX"],
        timeout_s=30,
        retry_policy=RetryPolicy(max_attempts=4),
        cost_policy=CostPolicy(
            billable=False,
            unit="request",
            unit_cost_usd=0.0,
            monthly_budget_usd=0.0,
        ),
        base_url="https://www.googleapis.com/customsearch/v1",
    ),
    "brave_search": ServiceContract(
        service_name="brave_search",
        owner="seo-data",
        tier="tier_1",
        module_path="src/apis/brave_search.py",
        auth_mode="api_key",
        required_env=["BRAVE_SEARCH_API_KEY"],
        timeout_s=30,
        retry_policy=RetryPolicy(max_attempts=4),
        cost_policy=CostPolicy(
            billable=False,
            unit="request",
            unit_cost_usd=0.0,
            monthly_budget_usd=0.0,
        ),
        base_url="https://api.search.brave.com/res/v1",
    ),
    "tavily_search": ServiceContract(
        service_name="tavily_search",
        owner="seo-research",
        tier="tier_2",
        module_path="src/apis/tavily_search.py",
        auth_mode="api_key",
        required_env=["TAVILY_API_KEY"],
        timeout_s=45,
        retry_policy=RetryPolicy(max_attempts=4),
        cost_policy=CostPolicy(
            billable=True,
            unit="search",
            unit_cost_usd=0.01,
            monthly_budget_usd=100.0,
        ),
        base_url="https://api.tavily.com",
    ),
    "perplexity_search": ServiceContract(
        service_name="perplexity_search",
        owner="seo-research",
        tier="tier_2",
        module_path="src/apis/perplexity_search.py",
        auth_mode="api_key",
        required_env=["PERPLEXITY_API_KEY"],
        timeout_s=45,
        retry_policy=RetryPolicy(max_attempts=4),
        cost_policy=CostPolicy(
            billable=True,
            unit="request",
            unit_cost_usd=0.02,
            monthly_budget_usd=100.0,
        ),
        base_url="https://api.perplexity.ai",
    ),
    "glm_search": ServiceContract(
        service_name="glm_search",
        owner="seo-research",
        tier="tier_2",
        module_path="src/apis/glm_search.py",
        auth_mode="api_key",
        required_env=["GLM_API_KEY"],
        timeout_s=45,
        retry_policy=RetryPolicy(max_attempts=4),
        cost_policy=CostPolicy(
            billable=True,
            unit="request",
            unit_cost_usd=0.01,
            monthly_budget_usd=100.0,
        ),
        base_url="https://open.bigmodel.cn/api/paas/v4",
    ),
    "youtube_data_api": ServiceContract(
        service_name="youtube_data_api",
        owner="media",
        tier="tier_2",
        module_path="src/apis/youtube.py",
        auth_mode="oauth2_or_api_key",
        required_env=["YOUTUBE_API_KEY"],
        timeout_s=30,
        retry_policy=RetryPolicy(max_attempts=4),
        cost_policy=CostPolicy(
            billable=True,
            unit="quota_unit",
            unit_cost_usd=0.0001,
            monthly_budget_usd=40.0,
        ),
        base_url="https://www.googleapis.com/youtube/v3",
    ),
}

_GLOBAL_BUDGET_MANAGER = ServiceBudgetManager()


def get_service_contract(service_name: str) -> ServiceContract:
    return SERVICE_REGISTRY[service_name]


def estimate_service_cost(service_name: str, units: float) -> float:
    contract = get_service_contract(service_name)
    return contract.cost_policy.estimate(units)


def enforce_service_budget(service_name: str, units: float = 1.0) -> BudgetEvent:
    return _GLOBAL_BUDGET_MANAGER.enforce(service_name=service_name, units=units)


def reset_service_budget(service_name: Optional[str] = None) -> None:
    _GLOBAL_BUDGET_MANAGER.reset(service_name=service_name)
