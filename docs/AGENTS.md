# Planning agents

All agent outputs are validated Pydantic contracts and wrapped in `AgentResult`.
Tool/provider/LLM failure must degrade to a typed result with errors and
provenance rather than presenting unsupported facts as verified.

| Agent | Input focus | Output | Tools / model work | Main failure behavior |
|---|---|---|---|---|
| `destination` | Destination and trip requirements | `DestinationResearchOutput` | LLM research, place grounding | Unavailable grounding keeps place suggestions unverified |
| `transport` | Origin, destination, dates, party | `TransportOutput` | Route and fare tools | Fares remain estimates with a source |
| `accommodation` | Destination, dates, party, preferences | `AccommodationOutput` | Places search/details | Unverified stays remain candidates, prices are estimates |
| `weather` | Destination coordinates and dates | `WeatherOutput` | Weather provider tool | Provider errors retain an explicit unavailable/source note |
| `activity` | Interests, constraints, destination | `ActivityOutput` | Places grounding and LLM suggestions | No ungrounded place is marked real |
| `local_intelligence` | Destination and traveler needs | `LocalIntelligenceOutput` | LLM and supported public data | Unavailable facts are not asserted as verified |
| `budget` | Budget, currency, options, constraints | `BudgetReport` | Deterministic Decimal optimizer | Clearly identifies over-budget/infeasible allocations |
| `itinerary` | Grounded activities, dates, budget, weather | `ItineraryPlan` | Deterministic clustering and schedule rules | Invalid candidates are omitted or flagged |
| `validation` | Itinerary, budget, timing, weather and constraints | `ValidationReport` | Deterministic validation rules | Issues retain severity and auto-fix information |

The supervisor parses requirements and produces a dependency-validated task plan;
it is orchestration rather than a specialist research agent. Booking/payment
work remains approval-gated and is not authorized by any agent output.
