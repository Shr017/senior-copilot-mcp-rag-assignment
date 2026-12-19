"""Composition root: builds every backend component from settings.

This is the one place where concrete classes are chosen and wired together.
Everything else receives its collaborators through its constructor, so a test
can assemble the same graph with a scripted retriever, in-process MCP servers
or a scripted language model by passing them here.
"""

from dataclasses import dataclass

from copilot.approvals.service import ApprovalService
from copilot.evidence.reconciler import EvidenceReconciler
from copilot.execution.executor import PlanExecutor
from copilot.llm.base import LlmProvider
from copilot.orchestrator import CopilotOrchestrator
from copilot.planning.base import Planner
from copilot.planning.llm_planner import ConfirmedWritePlanner, FallbackPlanner, LlmPlanner
from copilot.planning.rule_planner import RuleBasedPlanner
from copilot.planning.validator import PlanValidator
from copilot.registry.config import McpServerConfig
from copilot.registry.registry import ClientFactory, ToolRegistry
from copilot.retrieval.port import DocumentRetriever
from copilot.retrieval.rag_adapter import find_instruction_like_text
from copilot.settings import CopilotSettings
from copilot.store.sqlite_store import CopilotStore
from copilot.synthesis.base import Synthesizer
from copilot.synthesis.llm import LlmSynthesizer
from copilot.synthesis.template import TemplateSynthesizer
from opskit.approval import ApprovalSigner
from opskit.logging import get_logger
from opskit.retry import RetryPolicy

logger = get_logger(__name__)

OFFLINE_MODE = "offline"
LLM_MODE = "llm"


@dataclass(frozen=True, slots=True)
class Services:
    """The assembled components the HTTP routes use."""

    settings: CopilotSettings
    registry: ToolRegistry
    store: CopilotStore
    retriever: DocumentRetriever
    approvals: ApprovalService
    orchestrator: CopilotOrchestrator
    llm: LlmProvider | None

    @property
    def mode(self) -> str:
        """``llm`` when a language model plans and writes, otherwise ``offline``."""
        return LLM_MODE if self.llm is not None else OFFLINE_MODE


def build_services(
    settings: CopilotSettings,
    *,
    servers: list[McpServerConfig],
    retriever: DocumentRetriever,
    llm: LlmProvider | None,
    client_factory: ClientFactory | None = None,
) -> Services:
    """Wire the backend together.

    Args:
        settings: Backend configuration.
        servers: The MCP servers to connect to.
        retriever: The document retriever.
        llm: The language model provider, or None for offline mode.
        client_factory: How MCP connections are opened; replaced in tests.
            By default, streamable HTTP with the configured call timeout.

    Raises:
        ValueError: If an approval signing key is set but too short.
    """
    registry = ToolRegistry(
        servers,
        client_factory=client_factory,
        call_timeout_seconds=settings.mcp_call_timeout_seconds,
        discovery_timeout_seconds=settings.mcp_discovery_timeout_seconds,
        retry_policy=RetryPolicy(
            max_attempts=settings.mcp_max_attempts,
            base_delay_seconds=settings.mcp_retry_base_delay_seconds,
        ),
        client_id=settings.mcp_client_id,
    )
    store = CopilotStore(settings.copilot_db_path)
    signing_key = settings.approval_signing_key.get_secret_value()
    if not signing_key:
        logger.warning("approval_signing_key_missing", effect="approved writes will fail")
    approvals = ApprovalService(
        store,
        registry,
        ApprovalSigner(signing_key) if signing_key else None,
        ttl_seconds=settings.approval_ttl_seconds,
    )
    validator = PlanValidator(
        registry, max_steps=settings.plan_max_steps, max_fan_out=settings.plan_max_fan_out
    )
    rule_planner = RuleBasedPlanner(validator, max_fan_out=settings.plan_max_fan_out)
    planner: Planner = rule_planner
    synthesizer: Synthesizer = TemplateSynthesizer()
    if llm is not None:
        planner = ConfirmedWritePlanner(
            rule_planner,
            FallbackPlanner(
                LlmPlanner(llm, validator, max_corrections=settings.llm_plan_corrections),
                rule_planner,
            ),
        )
        synthesizer = LlmSynthesizer(llm, TemplateSynthesizer(), find_instruction_like_text)
    executor = PlanExecutor(
        registry,
        retriever,
        approvals,
        max_parallel_steps=settings.plan_max_parallel_steps,
        max_fan_out=settings.plan_max_fan_out,
    )
    orchestrator = CopilotOrchestrator(
        registry=registry,
        planner=planner,
        executor=executor,
        reconciler=EvidenceReconciler(),
        synthesizer=synthesizer,
        store=store,
        mode=LLM_MODE if llm is not None else OFFLINE_MODE,
        discovery_max_age_seconds=settings.mcp_discovery_max_age_seconds,
    )
    return Services(
        settings=settings,
        registry=registry,
        store=store,
        retriever=retriever,
        approvals=approvals,
        orchestrator=orchestrator,
        llm=llm,
    )
