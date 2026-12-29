import type { components } from "./schema";

type Schemas = components["schemas"];

export type Me = Schemas["MeOut"];
export type Incident = Schemas["IncidentOut"];
export type IncidentDetail = Schemas["IncidentDetail"];
export type IncidentPage = Schemas["Page_IncidentOut_"];
export type Investigation = Schemas["InvestigationDetail"];
export type InvestigationSummary = Schemas["InvestigationSummary"];
export type Evidence = Schemas["EvidenceOut"];
export type Hypothesis = Schemas["HypothesisOut"];
export type Observation = Schemas["ObservationOut"];
export type Usage = Schemas["UsageOut"];
export type Patch = Schemas["PatchDetail"];
export type Validation = Schemas["ValidationOut"];
export type Approval = Schemas["ApprovalOut"];
export type AuditEvent = Schemas["AuditOut"];
export type Dashboard = Schemas["DashboardOut"];
export type SettingsInfo = Schemas["SettingsOut"];
export type Scenario = Schemas["ScenarioOut"];
export type EvaluationPage = Schemas["Page_EvaluationSummary_"];
export type EvaluationDetail = Schemas["EvaluationDetail"];
export type Comparison = Schemas["ComparisonOut"];
export type ErrorResponse = Schemas["ErrorResponse"];
