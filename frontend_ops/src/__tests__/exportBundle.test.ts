/**
 * M7.7a — pure helpers + typed API client tests for the M7.3b
 * `POST /ops/incidents/{id}/export-bundle` route.
 *
 * Covers:
 *   - `EXPORTABLE_INCIDENT_STATUSES` / `isExportableStatus`
 *   - `getB5ConsoleBaseUrl()` env handling and fallback
 *   - `EXPORT_BUNDLE_AUDIT_EVENT_NAME` constant
 *   - `EvidenceExportReadSchema`, `ExportBundleResponseSchema`
 *     strict-extra rejection of forbidden keys
 *   - `exportEvidenceBundle(incidentId)` URL, method, header,
 *     and (absence of) body
 *
 * The fetch mock pattern mirrors `opsApiM5.test.ts`.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { exportEvidenceBundle } from '@/lib/opsApi';
import { OpsApiError } from '@/lib/opsApi';
import {
  DEFAULT_DEMO_USER_EMAIL,
  DEMO_USER_STORAGE_KEY,
} from '@/lib/demoUsers';
import {
  DEFAULT_B5_CONSOLE_BASE_URL,
  EXPORTABLE_INCIDENT_STATUSES,
  EXPORT_BUNDLE_AUDIT_EVENT_NAME,
  getB5ConsoleBaseUrl,
  isExportableStatus,
} from '@/lib/exportBundle';
import {
  EvidenceExportReadSchema,
  ExportBundleResponseSchema,
} from '@/lib/opsSchemas';

/* ------------------------------------------------------------------ *
 * Fetch mock helpers (same pattern as opsApiM5.test.ts)              *
 * ------------------------------------------------------------------ */

type CapturedRequest = {
  url: string;
  init: RequestInit;
};

function mockFetchOnce(body: unknown, init: ResponseInit = { status: 201 }) {
  const captured: CapturedRequest[] = [];
  const fetchMock = vi.fn(async (url: unknown, requestInit?: unknown) => {
    captured.push({
      url: String(url),
      init: (requestInit as RequestInit) ?? {},
    });
    return new Response(JSON.stringify(body), {
      status: init.status ?? 201,
      headers: { 'Content-Type': 'application/json' },
    });
  });
  vi.stubGlobal('fetch', fetchMock);
  return { fetchMock, captured };
}

function getHeader(init: RequestInit, name: string): string | null {
  const headers = (init.headers ?? {}) as Record<string, string>;
  for (const [k, v] of Object.entries(headers)) {
    if (k.toLowerCase() === name.toLowerCase()) {
      return v;
    }
  }
  return null;
}

function setStoredDemoUser(email: string | null): void {
  if (email === null) {
    window.localStorage.removeItem(DEMO_USER_STORAGE_KEY);
  } else {
    window.localStorage.setItem(DEMO_USER_STORAGE_KEY, email);
  }
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  delete process.env.NEXT_PUBLIC_B5_BASE_URL;
});

/* ------------------------------------------------------------------ *
 * Canned valid response                                              *
 * ------------------------------------------------------------------ */

const VALID_EXPORT_BODY = {
  evidence_export: {
    id: 'ee_001',
    incident_id: 'inc_001',
    bundle_id: 'ops_export_inc_001_aaaaaaaaaaaa',
    export_status: 'SUCCEEDED',
    bundle_path: '/var/lib/exports/ops_export_inc_001_aaaaaaaaaaaa',
    created_at: '2026-05-04T12:00:00Z',
  },
  audit_event_name: 'evidence.exported',
  audit_log_id: 'aud_export_001',
};

/* ------------------------------------------------------------------ *
 * 1. Pure helpers                                                    *
 * ------------------------------------------------------------------ */

describe('export bundle pure helpers', () => {
  it('exposes EXPORT_BUNDLE_AUDIT_EVENT_NAME = "evidence.exported"', () => {
    expect(EXPORT_BUNDLE_AUDIT_EVENT_NAME).toBe('evidence.exported');
  });

  it('treats RESOLVED and CLOSED as exportable', () => {
    expect(isExportableStatus('RESOLVED')).toBe(true);
    expect(isExportableStatus('CLOSED')).toBe(true);
    expect(EXPORTABLE_INCIDENT_STATUSES.has('RESOLVED')).toBe(true);
    expect(EXPORTABLE_INCIDENT_STATUSES.has('CLOSED')).toBe(true);
  });

  it('treats OPEN, WAITING_HUMAN, ACTION_SUBMITTED as non-exportable', () => {
    expect(isExportableStatus('OPEN')).toBe(false);
    expect(isExportableStatus('WAITING_HUMAN')).toBe(false);
    expect(isExportableStatus('ACTION_SUBMITTED')).toBe(false);
  });

  it('falls back to the default B5 console URL when env is unset', () => {
    delete process.env.NEXT_PUBLIC_B5_BASE_URL;
    expect(getB5ConsoleBaseUrl()).toBe(DEFAULT_B5_CONSOLE_BASE_URL);
  });

  it('reads NEXT_PUBLIC_B5_BASE_URL when present and trims trailing slash', () => {
    process.env.NEXT_PUBLIC_B5_BASE_URL = 'https://b5.example.com/';
    expect(getB5ConsoleBaseUrl()).toBe('https://b5.example.com');
  });

  it('treats an empty NEXT_PUBLIC_B5_BASE_URL as unset', () => {
    process.env.NEXT_PUBLIC_B5_BASE_URL = '';
    expect(getB5ConsoleBaseUrl()).toBe(DEFAULT_B5_CONSOLE_BASE_URL);
  });
});

/* ------------------------------------------------------------------ *
 * 2. Schema strictness                                               *
 * ------------------------------------------------------------------ */

describe('M7.3b export schemas', () => {
  it('parses a valid evidence_export shape', () => {
    const parsed = EvidenceExportReadSchema.parse(
      VALID_EXPORT_BODY.evidence_export,
    );
    expect(parsed.id).toBe('ee_001');
    expect(parsed.bundle_id).toBe('ops_export_inc_001_aaaaaaaaaaaa');
    expect(parsed.export_status).toBe('SUCCEEDED');
  });

  it('parses a valid full export response shape', () => {
    const parsed = ExportBundleResponseSchema.parse(VALID_EXPORT_BODY);
    expect(parsed.audit_event_name).toBe('evidence.exported');
    expect(parsed.audit_log_id).toBe('aud_export_001');
    expect(parsed.evidence_export.id).toBe('ee_001');
  });

  it('rejects unknown audit_event_name (drift)', () => {
    const drifted = {
      ...VALID_EXPORT_BODY,
      audit_event_name: 'evidence.exported.v2',
    };
    expect(() => ExportBundleResponseSchema.parse(drifted)).toThrow();
  });

  it('rejects unknown export_status (drift)', () => {
    const drifted = {
      ...VALID_EXPORT_BODY,
      evidence_export: {
        ...VALID_EXPORT_BODY.evidence_export,
        export_status: 'PENDING',
      },
    };
    expect(() => ExportBundleResponseSchema.parse(drifted)).toThrow();
  });

  it('rejects forbidden LLM / oracle / secret keys at the top level', () => {
    for (const polluteKey of [
      'chain_of_thought',
      'prompt',
      'llm_response',
      'oracle_truth_id',
      'case_id',
      'evaluation_id',
      'api_key',
    ]) {
      const polluted = {
        ...VALID_EXPORT_BODY,
        [polluteKey]: 'leak',
      };
      expect(
        () => ExportBundleResponseSchema.parse(polluted),
        `top-level ${polluteKey} should be rejected`,
      ).toThrow();
    }
  });

  it('rejects forbidden keys nested inside evidence_export', () => {
    for (const polluteKey of [
      'chain_of_thought',
      'prompt',
      'llm_response',
      'oracle_truth_id',
    ]) {
      const polluted = {
        ...VALID_EXPORT_BODY,
        evidence_export: {
          ...VALID_EXPORT_BODY.evidence_export,
          [polluteKey]: 'leak',
        },
      };
      expect(
        () => ExportBundleResponseSchema.parse(polluted),
        `evidence_export.${polluteKey} should be rejected`,
      ).toThrow();
    }
  });
});

/* ------------------------------------------------------------------ *
 * 3. exportEvidenceBundle client                                     *
 * ------------------------------------------------------------------ */

describe('exportEvidenceBundle (M7.3b)', () => {
  it('POSTs to /ops/incidents/{id}/export-bundle', async () => {
    const { captured } = mockFetchOnce(VALID_EXPORT_BODY);
    await exportEvidenceBundle('inc_001');
    expect(captured).toHaveLength(1);
    expect(captured[0].url).toBe(
      '/ops/incidents/inc_001/export-bundle',
    );
    expect(captured[0].init.method).toBe('POST');
  });

  it('sends X-Demo-User-Email from localStorage at request time', async () => {
    setStoredDemoUser('approver@example.com');
    const { captured } = mockFetchOnce(VALID_EXPORT_BODY);
    await exportEvidenceBundle('inc_001');
    expect(getHeader(captured[0].init, 'X-Demo-User-Email')).toBe(
      'approver@example.com',
    );
  });

  it('falls back to the default demo user when storage is empty', async () => {
    setStoredDemoUser(null);
    const { captured } = mockFetchOnce(VALID_EXPORT_BODY);
    await exportEvidenceBundle('inc_001');
    expect(getHeader(captured[0].init, 'X-Demo-User-Email')).toBe(
      DEFAULT_DEMO_USER_EMAIL,
    );
  });

  it('sends no request body and no Content-Type header', async () => {
    const { captured } = mockFetchOnce(VALID_EXPORT_BODY);
    await exportEvidenceBundle('inc_001');
    expect(captured[0].init.body).toBeUndefined();
    expect(getHeader(captured[0].init, 'Content-Type')).toBeNull();
  });

  it('encodes the incident id', async () => {
    const { captured } = mockFetchOnce(VALID_EXPORT_BODY);
    await exportEvidenceBundle('inc/with spaces');
    expect(captured[0].url).toBe(
      `/ops/incidents/${encodeURIComponent('inc/with spaces')}/export-bundle`,
    );
  });

  it('parses a valid backend response and returns bundle_id', async () => {
    mockFetchOnce(VALID_EXPORT_BODY);
    const result = await exportEvidenceBundle('inc_001');
    expect(result.evidence_export.bundle_id).toBe(
      'ops_export_inc_001_aaaaaaaaaaaa',
    );
    expect(result.evidence_export.export_status).toBe('SUCCEEDED');
    expect(result.audit_event_name).toBe('evidence.exported');
    expect(result.audit_log_id).toBe('aud_export_001');
  });

  it('throws OpsApiError on 409 carrying INCIDENT_STATUS_NOT_EXPORTABLE', async () => {
    const fetchMock = vi.fn(
      async () =>
        new Response(
          JSON.stringify({ detail: 'INCIDENT_STATUS_NOT_EXPORTABLE' }),
          {
            status: 409,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
    );
    vi.stubGlobal('fetch', fetchMock);
    await expect(exportEvidenceBundle('inc_001')).rejects.toMatchObject({
      kind: 'http',
      status: 409,
      detail: 'INCIDENT_STATUS_NOT_EXPORTABLE',
    });
  });

  it('throws OpsApiError on 404 incident-not-found', async () => {
    const fetchMock = vi.fn(
      async () =>
        new Response(JSON.stringify({ detail: 'incident not found' }), {
          status: 404,
          headers: { 'Content-Type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', fetchMock);
    await expect(exportEvidenceBundle('inc_001')).rejects.toBeInstanceOf(
      OpsApiError,
    );
  });

  it('rejects a successful response that fails strict-extra parse', async () => {
    const polluted = {
      ...VALID_EXPORT_BODY,
      chain_of_thought: 'leak',
    };
    mockFetchOnce(polluted);
    await expect(exportEvidenceBundle('inc_001')).rejects.toMatchObject({
      kind: 'parse',
    });
  });
});
