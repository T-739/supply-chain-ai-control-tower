/**
 * Operations API client.
 *
 * Read helpers (M4.2): `fetchHealth`, `fetchIncidents`,
 * `fetchIncidentDetail`, `fetchIncidentAudit`.
 *
 * Write helpers (M4.7+): `postHumanDecision`. Write helpers attach
 * the `X-Demo-User-Email` header, read at request time from
 * `localStorage` via `getCurrentDemoUserEmail()` (NOT from React
 * state) so a stale component value cannot cause a request to be
 * signed by the wrong demo user.
 *
 * Every helper:
 *   1. Builds the URL under `/ops/...` (browser) or against the
 *      configured base URL (server).
 *   2. Issues `fetch` with JSON Accept header (and JSON body /
 *      Content-Type for writes).
 *   3. On HTTP error, parses the FastAPI `{ detail }` envelope and
 *      throws a typed `OpsApiError`.
 *   4. On success, validates the response body with the matching
 *      Zod schema so backend/frontend drift fails loudly with a
 *      clear stack trace instead of producing `undefined`s deep in
 *      the UI.
 */

import { z } from 'zod';

import {
  buildDemoUserHeader,
  getCurrentDemoUserEmail,
} from './demoUsers';
import {
  OPS_API_BROWSER_PREFIX,
  getOperationsApiBaseUrl,
} from './opsApiConfig';
import {
  ApiErrorBodySchema,
  AuditTimelineResponseSchema,
  HealthInfoSchema,
  HumanDecisionCreateResponseSchema,
  IncidentDetailResponseSchema,
  IncidentListResponseSchema,
  RunRecommendationResponseSchema,
  type AuditTimelineResponse,
  type HealthInfo,
  type HumanDecisionCreateRequest,
  type HumanDecisionCreateResponse,
  type IncidentDetailResponse,
  type IncidentListQuery,
  type IncidentListResponse,
  type RunRecommendationResponse,
} from './opsSchemas';

/* ------------------------------------------------------------- *
 * Error type                                                    *
 * ------------------------------------------------------------- */

/**
 * Categorisation for `OpsApiError`. Lets UI code branch without
 * sniffing status codes.
 *
 *   - `network`     — fetch itself rejected (DNS, refused, offline).
 *   - `http`        — non-2xx status from the API.
 *   - `parse`       — 2xx body did not match the Zod schema.
 *   - `decode`      — body was not valid JSON.
 */
export type OpsApiErrorKind = 'network' | 'http' | 'parse' | 'decode';

export class OpsApiError extends Error {
  readonly kind: OpsApiErrorKind;
  readonly status?: number;
  /** FastAPI `detail` string when the server returned one. */
  readonly detail?: string;
  /** The path the helper attempted to call. */
  readonly path: string;

  constructor(
    kind: OpsApiErrorKind,
    path: string,
    message: string,
    options: { status?: number; detail?: string; cause?: unknown } = {},
  ) {
    super(message, options.cause ? { cause: options.cause } : undefined);
    this.name = 'OpsApiError';
    this.kind = kind;
    this.path = path;
    this.status = options.status;
    this.detail = options.detail;
  }
}

/* ------------------------------------------------------------- *
 * URL building                                                  *
 * ------------------------------------------------------------- */

function isBrowser(): boolean {
  return typeof window !== 'undefined';
}

/**
 * Build the absolute or browser-relative URL for an `/ops` path.
 * In the browser we keep the path relative so the Next.js rewrite
 * proxies to the Operations API; on the server we resolve against
 * the configured base URL.
 */
function buildOpsUrl(
  pathSuffix: string,
  query?: Record<string, string | undefined>,
): string {
  const cleanedSuffix = pathSuffix.startsWith('/')
    ? pathSuffix
    : `/${pathSuffix}`;
  const base = isBrowser()
    ? OPS_API_BROWSER_PREFIX
    : `${getOperationsApiBaseUrl()}${OPS_API_BROWSER_PREFIX}`;
  const fullPath = `${base}${cleanedSuffix}`;

  if (!query) {
    return fullPath;
  }
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') {
      params.append(key, value);
    }
  }
  const qs = params.toString();
  return qs ? `${fullPath}?${qs}` : fullPath;
}

/* ------------------------------------------------------------- *
 * Core fetch helper                                             *
 * ------------------------------------------------------------- */

async function handleResponse<T>(
  pathForError: string,
  response: Response,
  schema: z.ZodType<T>,
): Promise<T> {
  if (!response.ok) {
    let detail: string | undefined;
    try {
      const body: unknown = await response.json();
      const parsed = ApiErrorBodySchema.safeParse(body);
      if (parsed.success) {
        detail = parsed.data.detail;
      }
    } catch {
      // Body was not JSON or not the expected envelope; leave
      // `detail` undefined and fall back to the status text. (422
      // validation responses carry a list, not a string — they
      // intentionally do not match `ApiErrorBodySchema`.)
    }
    throw new OpsApiError(
      'http',
      pathForError,
      detail ?? `request to ${pathForError} failed with status ${response.status}`,
      { status: response.status, detail },
    );
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch (err) {
    throw new OpsApiError(
      'decode',
      pathForError,
      `response from ${pathForError} was not valid JSON`,
      { status: response.status, cause: err },
    );
  }

  const parsed = schema.safeParse(body);
  if (!parsed.success) {
    throw new OpsApiError(
      'parse',
      pathForError,
      `response from ${pathForError} did not match expected schema`,
      { status: response.status, cause: parsed.error },
    );
  }
  return parsed.data;
}

async function fetchAndParse<T>(
  pathForError: string,
  url: string,
  schema: z.ZodType<T>,
  init?: RequestInit,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    throw new OpsApiError(
      'network',
      pathForError,
      `network failure calling ${pathForError}`,
      { cause: err },
    );
  }
  return handleResponse(pathForError, response, schema);
}

async function postAndParse<T>(
  pathForError: string,
  url: string,
  schema: z.ZodType<T>,
  body: unknown,
  extraHeaders: Record<string, string> = {},
): Promise<T> {
  // `body === undefined` means "no request body" — used by routes
  // like POST /ops/incidents/{id}/run-recommendation that take only
  // path params + headers. We omit `Content-Type` in that case so
  // the request does not advertise a body it isn't sending.
  const hasBody = body !== undefined;
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...(hasBody ? { 'Content-Type': 'application/json' } : {}),
    ...extraHeaders,
  };
  const init: RequestInit = {
    method: 'POST',
    headers,
    ...(hasBody ? { body: JSON.stringify(body) } : {}),
  };
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch (err) {
    throw new OpsApiError(
      'network',
      pathForError,
      `network failure calling ${pathForError}`,
      { cause: err },
    );
  }
  return handleResponse(pathForError, response, schema);
}

/* ------------------------------------------------------------- *
 * Public read-route helpers                                     *
 * ------------------------------------------------------------- */

export function fetchHealth(init?: RequestInit): Promise<HealthInfo> {
  const path = '/health';
  return fetchAndParse(`/ops${path}`, buildOpsUrl(path), HealthInfoSchema, init);
}

export function fetchIncidents(
  query: IncidentListQuery = {},
  init?: RequestInit,
): Promise<IncidentListResponse> {
  const path = '/incidents';
  return fetchAndParse(
    `/ops${path}`,
    buildOpsUrl(path, {
      organization_id: query.organization_id,
      status: query.status,
      severity: query.severity,
      incident_type: query.incident_type,
    }),
    IncidentListResponseSchema,
    init,
  );
}

export function fetchIncidentDetail(
  incidentId: string,
  init?: RequestInit,
): Promise<IncidentDetailResponse> {
  const path = `/incidents/${encodeURIComponent(incidentId)}`;
  return fetchAndParse(
    `/ops${path}`,
    buildOpsUrl(path),
    IncidentDetailResponseSchema,
    init,
  );
}

export function fetchIncidentAudit(
  incidentId: string,
  init?: RequestInit,
): Promise<AuditTimelineResponse> {
  const path = `/incidents/${encodeURIComponent(incidentId)}/audit`;
  return fetchAndParse(
    `/ops${path}`,
    buildOpsUrl(path),
    AuditTimelineResponseSchema,
    init,
  );
}

/* ------------------------------------------------------------- *
 * Public write-route helpers                                    *
 * ------------------------------------------------------------- */

/**
 * Sign a human decision against an incident.
 *
 * Reads the demo identity from `localStorage` at the moment the
 * request fires (NOT from React state) via
 * `getCurrentDemoUserEmail()`, then attaches the
 * `X-Demo-User-Email` header. Backend rejects missing / unknown /
 * inactive users with 401 (per ADR-005).
 *
 * Backend service-layer rules to be aware of when writing UI:
 *   - REJECT and OVERRIDE require a non-empty rationale (whitespace
 *     stripped) — backend returns 409 otherwise.
 *   - APPROVE allows an empty / omitted rationale.
 *   - REQUEST_MORE_INFO allows an omitted rationale.
 *   - Schema-level `extra="forbid"` on the backend — any extra
 *     field returns 422.
 *   - Signing does NOT change incident status; it only appends one
 *     `human_decisions` row plus one `audit_logs` row.
 */
export function postHumanDecision(
  incidentId: string,
  payload: HumanDecisionCreateRequest,
): Promise<HumanDecisionCreateResponse> {
  const path = `/incidents/${encodeURIComponent(incidentId)}/human-decision`;
  return postAndParse(
    `/ops${path}`,
    buildOpsUrl(path),
    HumanDecisionCreateResponseSchema,
    payload,
    buildDemoUserHeader(getCurrentDemoUserEmail()),
  );
}

/**
 * Run the rules-first recommendation pipeline for one incident.
 *
 * No request body — the route takes only the path id and the demo
 * identity header. Backend writes one `recommendations` row, one
 * `policy_decisions` row, and one `audit_logs` row
 * (`event_name="recommendation.run"`) atomically; on success the
 * route-pair is returned in the 201 response.
 *
 * Backend error mapping the UI should be ready for:
 *   - 401 missing / unknown / inactive demo user (per ADR-005)
 *   - 404 incident not found
 *   - 409 non-stockout incident, invalid severity, or DB-level
 *     uniqueness collision (translated by the route)
 *
 * v0.1 is rules-first: there is NO live LLM call. The response
 * shape (`RunRecommendationResponse` on the backend, `extra="forbid"`)
 * does not surface `llm_call_log_id` even though the column exists.
 */
export function postRunRecommendation(
  incidentId: string,
): Promise<RunRecommendationResponse> {
  const path = `/incidents/${encodeURIComponent(incidentId)}/run-recommendation`;
  return postAndParse(
    `/ops${path}`,
    buildOpsUrl(path),
    RunRecommendationResponseSchema,
    undefined,
    buildDemoUserHeader(getCurrentDemoUserEmail()),
  );
}
