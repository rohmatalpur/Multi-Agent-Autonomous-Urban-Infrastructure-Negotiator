"""
event_ingestion_node — Parses raw city event text into structured CityEvent objects.

Input:  raw_event_input (free-text city alert string)
Output: parsed_events (list[CityEvent])

Uses structured LLM output to extract event_type, severity, affected_zones,
and timestamp from unstructured alert text.
"""
import uuid
from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from config.logging_config import get_logger
from config.settings import settings
from config.zone_agent_map import AGENT_ZONE_MAP
from state.models import CityEvent
from state.orchestrator_state import OrchestratorState

logger = get_logger(__name__)

ZONE_IDS = list(AGENT_ZONE_MAP.values())


class ParsedEvent(BaseModel):
    """A single parsed city event."""
    event_type: str = Field(description="One of: weather, accident, gathering, outage, maintenance, out_of_domain")
    severity: str = Field(description="One of: low, medium, high, critical")
    affected_zones: list[str] = Field(description="List of zone IDs affected by this event")
    raw_description: str = Field(description="Brief description of this specific incident")


class ParsedCityEvents(BaseModel):
    """Structured output from event ingestion LLM."""
    events: list[ParsedEvent] = Field(
        description="List of parsed city events, one per distinct incident type"
    )


INGESTION_SYSTEM = f"""You are a city incident parser for the AUIN system.
Parse incoming city alert text into structured events.

event_type must be one of: 'weather', 'accident', 'gathering', 'outage', 'maintenance', 'out_of_domain'
severity must be one of: 'low', 'medium', 'high', 'critical'
affected_zones must be subset of: {ZONE_IDS}

Rules:
- Each distinct incident type is a separate event
- If a zone is not explicitly mentioned, infer from context (weather events → weather_zone is flood-prone; power events → power_grid_zone)
- One storm + one accident = two separate CityEvent objects
- Default to 'high' severity if unclear but impactful
- maintenance: Routine inspections, preventive checks, scheduled servicing of infrastructure. Always 'low' or 'medium' severity. Zone MUST be specified in affected_zones. IMPORTANT: A single maintenance task — even if it mentions multiple steps or components — is always ONE event. Do NOT split it. Only create multiple events when the input contains genuinely distinct incident types (e.g., a storm AND an accident). If the raw_description explicitly names a specific resource ID (e.g., 'drainage_pump_03'), include that resource ID verbatim in raw_description so downstream agents can identify it.
- out_of_domain: Use ONLY when input has NO relation to city infrastructure resources, utilities, emergencies, traffic, or maintenance. Set severity='low', affected_zones=[], and include a one-sentence reason in raw_description explaining what AUIN handles."""

INGESTION_HUMAN = """Parse this city alert into structured events:

{raw_input}

Return a list of CityEvent objects."""


def event_ingestion_node(state: OrchestratorState) -> dict:
    """Parse raw event text into structured CityEvent list."""
    raw_input = state.get("raw_event_input", "")
    logger.info("Event ingestion started", input_length=len(raw_input))

    now = datetime.now(timezone.utc).isoformat()

    try:
        llm = ChatOpenAI(
            model=settings.llm_model,
            temperature=0.0,
            openai_api_key=settings.openai_api_key,
        ).with_structured_output(ParsedCityEvents)

        result: ParsedCityEvents = llm.invoke([
            SystemMessage(content=INGESTION_SYSTEM),
            HumanMessage(content=INGESTION_HUMAN.format(raw_input=raw_input)),
        ])

        parsed_events: list[CityEvent] = []
        for e in result.events:
            event: CityEvent = {
                "event_id": str(uuid.uuid4()),
                "event_type": e.event_type,
                "severity": e.severity,
                "affected_zones": e.affected_zones if e.affected_zones else list(ZONE_IDS),
                "timestamp": now,
                "raw_description": e.raw_description or raw_input[:200],
            }
            parsed_events.append(event)

    except Exception as e:
        logger.error("Event ingestion LLM failed", error=str(e))
        # Fallback: create a generic high-severity event for all zones
        parsed_events = [
            CityEvent(
                event_id=str(uuid.uuid4()),
                event_type="weather",
                severity="high",
                affected_zones=ZONE_IDS,
                timestamp=now,
                raw_description=raw_input[:500],
            )
        ]

    logger.info("Event ingestion complete", num_events=len(parsed_events))
    return {"parsed_events": parsed_events}
