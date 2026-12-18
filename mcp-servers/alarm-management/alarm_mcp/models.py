"""Tool contracts that differ from the Alarm API's own request and response.

Most tools use the connector's models unchanged. The models here exist where
the tool offers more than the endpoint does, as with pagination handling.
"""

from pydantic import BaseModel, Field

from connectors.alarm_api.request_models import AlarmListRequest, RequestModel
from connectors.alarm_api.response_models import Alarm

MAX_ALARMS_PER_CALL = 1000
DEFAULT_ALARMS_PER_CALL = 200


class NoArguments(RequestModel):
    """A tool that takes no arguments."""


class GetAlarmsInput(AlarmListRequest):
    """Alarm filters plus control over pagination."""

    fetch_all_pages: bool = Field(
        default=False,
        description=(
            "When true the server follows pagination itself and returns every matching "
            "alarm up to max_items; 'page' is then ignored."
        ),
    )
    max_items: int = Field(
        default=DEFAULT_ALARMS_PER_CALL,
        ge=1,
        le=MAX_ALARMS_PER_CALL,
        description="Upper bound on alarms returned when fetch_all_pages is true.",
    )


class GetAlarmsOutput(BaseModel):
    """Alarms matching the filters."""

    alarms: list[Alarm]
    returned: int = Field(description="Number of alarms in this result.")
    total_items: int = Field(description="Number of alarms matching the filters on the server.")
    page: int = Field(description="Page number of this result; 1 when all pages were fetched.")
    pages_fetched: int
    has_more: bool = Field(description="True when the server holds matching alarms not returned.")
