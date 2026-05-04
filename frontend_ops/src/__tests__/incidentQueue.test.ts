import { describe, expect, it } from 'vitest';

import {
  DEFAULT_FILTERS,
  distinctValues,
  filterIncidents,
  formatTimestamp,
  isSlaOverdue,
  summarizeIncidents,
} from '@/lib/incidentQueue';
import type { IncidentRead, IncidentStatus } from '@/lib/opsSchemas';

function inc(overrides: Partial<IncidentRead>): IncidentRead {
  return {
    id: 'inc_default',
    organization_id: 'org_demo',
    network_id: null,
    title: 'Default title',
    incident_type: 'stockout',
    severity: 'MEDIUM',
    status: 'OPEN' satisfies IncidentStatus,
    created_at: '2026-05-01T00:00:00Z',
    updated_at: '2026-05-01T00:00:00Z',
    sla_deadline_at: null,
    ...overrides,
  };
}

describe('incidentQueue — filterIncidents', () => {
  const items = [
    inc({ id: 'a', title: 'SKU-A short', status: 'OPEN', severity: 'LOW', incident_type: 'stockout' }),
    inc({ id: 'b', title: 'SKU-B short', status: 'WAITING_HUMAN', severity: 'HIGH', incident_type: 'stockout' }),
    inc({ id: 'c', title: 'Carrier delay X', status: 'RESOLVED', severity: 'MEDIUM', incident_type: 'carrier_delay' }),
  ];

  it('returns everything when no filters are applied', () => {
    expect(filterIncidents(items, DEFAULT_FILTERS).map((i) => i.id)).toEqual([
      'a',
      'b',
      'c',
    ]);
  });

  it('filters by status', () => {
    const out = filterIncidents(items, { ...DEFAULT_FILTERS, status: 'WAITING_HUMAN' });
    expect(out.map((i) => i.id)).toEqual(['b']);
  });

  it('filters by severity', () => {
    const out = filterIncidents(items, { ...DEFAULT_FILTERS, severity: 'HIGH' });
    expect(out.map((i) => i.id)).toEqual(['b']);
  });

  it('filters by incident type', () => {
    const out = filterIncidents(items, { ...DEFAULT_FILTERS, incidentType: 'carrier_delay' });
    expect(out.map((i) => i.id)).toEqual(['c']);
  });

  it('searches case-insensitively over title and id', () => {
    expect(
      filterIncidents(items, { ...DEFAULT_FILTERS, search: 'sku-' }).map((i) => i.id),
    ).toEqual(['a', 'b']);
    expect(
      filterIncidents(items, { ...DEFAULT_FILTERS, search: 'CARRIER' }).map((i) => i.id),
    ).toEqual(['c']);
    expect(
      filterIncidents(items, { ...DEFAULT_FILTERS, search: 'a' }).map((i) => i.id),
    ).toEqual(['a', 'c']); // 'a' matches inc id 'a' and "Carrier delay" lowercased
  });
});

describe('incidentQueue — distinctValues', () => {
  it('returns sorted unique non-empty values for a key', () => {
    const items = [
      inc({ severity: 'HIGH' }),
      inc({ severity: 'LOW' }),
      inc({ severity: 'HIGH' }),
      inc({ severity: 'MEDIUM' }),
    ];
    expect(distinctValues(items, 'severity')).toEqual(['HIGH', 'LOW', 'MEDIUM']);
  });
});

describe('incidentQueue — summarizeIncidents', () => {
  const fixedNow = new Date('2026-05-03T12:00:00Z');

  it('counts total / open / waiting-human / high-severity / overdue against a fixed now', () => {
    const items = [
      inc({ id: '1', status: 'OPEN', severity: 'LOW' }),
      inc({ id: '2', status: 'OPEN', severity: 'HIGH' }),
      inc({
        id: '3',
        status: 'WAITING_HUMAN',
        severity: 'high', // case-insensitive
        sla_deadline_at: '2026-05-01T00:00:00Z', // before fixedNow → overdue
      }),
      inc({
        id: '4',
        status: 'RESOLVED',
        severity: 'MEDIUM',
        sla_deadline_at: '2026-05-10T00:00:00Z', // after fixedNow → not overdue
      }),
      inc({ id: '5', status: 'CLOSED', severity: 'LOW', sla_deadline_at: null }),
    ];
    expect(summarizeIncidents(items, fixedNow)).toEqual({
      total: 5,
      open: 2,
      waitingHuman: 1,
      highSeverity: 2,
      overdueSla: 1,
    });
  });

  it('reports zero overdue when no SLA deadlines are present', () => {
    const items = [inc({ sla_deadline_at: null }), inc({ sla_deadline_at: undefined })];
    const s = summarizeIncidents(items, fixedNow);
    expect(s.overdueSla).toBe(0);
  });
});

describe('incidentQueue — formatTimestamp / isSlaOverdue', () => {
  it('formatTimestamp returns "—" for null/undefined and formats ISO strings', () => {
    expect(formatTimestamp(null)).toBe('—');
    expect(formatTimestamp(undefined)).toBe('—');
    expect(formatTimestamp('2026-05-03T07:30:00Z')).toBe('2026-05-03 07:30 UTC');
  });

  it('isSlaOverdue is false when value is missing or in the future', () => {
    const fixedNow = new Date('2026-05-03T12:00:00Z');
    expect(isSlaOverdue(null, fixedNow)).toBe(false);
    expect(isSlaOverdue(undefined, fixedNow)).toBe(false);
    expect(isSlaOverdue('2026-05-04T00:00:00Z', fixedNow)).toBe(false);
    expect(isSlaOverdue('2026-05-01T00:00:00Z', fixedNow)).toBe(true);
  });
});
