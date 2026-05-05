/**
 * Operator Console landing page — M4.4.
 *
 * The queue is now the product entry point. The decision /
 * audit / demo-user-context cards from M4.1–M4.3 still appear
 * below the table as a "what's next" map of the M4 work.
 *
 * Sections still to land in later M4 slices:
 *   - M4.5 Incident Detail
 *   - M4.6 Audit Timeline UI
 *   - M4.7 Human Decision action UI
 *   - M4.8 Run Recommendation trigger
 */

import { IncidentQueue } from '@/components/IncidentQueue';
import { StockoutCandidatePanel } from '@/components/StockoutCandidatePanel';

type Placeholder = {
  title: string;
  slice: string;
  description: string;
  status: 'wired' | 'pending';
};

const PLACEHOLDERS: Placeholder[] = [
  {
    title: 'Incident Queue',
    slice: 'M4.4',
    description:
      'List of live exceptions (stockout-first, then carrier delay) with severity, status, SLA, and recommended route. The product entry point — not a generic dashboard.',
    status: 'wired',
  },
  {
    title: 'Decision Workspace',
    slice: 'M4.5 / M4.7 / M4.8',
    description:
      'Per-incident detail with event context, evidence, governed recommendation, policy decision, and human-decision controls (approve / reject / override / request info). Rationale is required for reject and override.',
    status: 'pending',
  },
  {
    title: 'Audit Timeline',
    slice: 'M4.6',
    description:
      'Append-only audit view: events, recommendations, policy decisions, human decisions, status transitions. Read-only — the database trigger rejects updates and deletes.',
    status: 'pending',
  },
  {
    title: 'Demo User Context',
    slice: 'M4.3',
    description:
      'Seeded demo identity selector (ops_manager / approver / admin) persisted to localStorage and reused as the X-Demo-User-Email header on future write requests. Not a real authentication system.',
    status: 'wired',
  },
];

export default function OperatorConsoleHome() {
  return (
    <div className="ops-home">
      <IncidentQueue />

      <StockoutCandidatePanel />

      <section
        className="ops-home__placeholders"
        aria-label="Operator Console sections (status map)"
      >
        <h2>Workspace sections</h2>
        <ul className="ops-home__cards">
          {PLACEHOLDERS.map((p) => (
            <li className="ops-card" key={p.title}>
              <div className="ops-card__head">
                <h3 className="ops-card__title">{p.title}</h3>
                <span className="ops-card__slice">{p.slice}</span>
              </div>
              <p className="ops-card__desc">{p.description}</p>
              <p className="ops-card__stub">
                {p.status === 'wired'
                  ? 'Wired.'
                  : 'Placeholder — not wired yet.'}
              </p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
