/**
 * Operator Console landing page — M4.1 skeleton.
 *
 * Intentionally static. No backend calls, no demo-user wiring,
 * no incident data. Each section below is a placeholder that the
 * later M4 slices replace with real functionality:
 *
 *   - M4.2 API client + Zod schemas
 *   - M4.3 Demo user switcher (X-Demo-User-Email header)
 *   - M4.4 Incident Queue
 *   - M4.5 Incident Detail
 *   - M4.6 Decision Workspace
 *   - M4.7 Audit Timeline UI
 *   - M4.8 Recommendation trigger UI
 */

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
    status: 'pending',
  },
  {
    title: 'Decision Workspace',
    slice: 'M4.5 / M4.6 / M4.8',
    description:
      'Per-incident detail with event context, evidence, governed recommendation, policy decision, and human-decision controls (approve / reject / override / request info). Rationale is required for reject and override.',
    status: 'pending',
  },
  {
    title: 'Audit Timeline',
    slice: 'M4.7',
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
      <header className="ops-home__header">
        <h1>Operator Console</h1>
        <p className="ops-home__lede">
          Supervised decision workspace for supply-chain exceptions. Operators
          triage incidents, review governed recommendations, and sign decisions
          that the policy gate then routes to action. This surface is
          incident-driven by design — there is no chat box and no free-form
          agent prompt.
        </p>
        <p className="ops-home__separation">
          This app is <strong>frontend_ops/</strong>. It is independent from{' '}
          <strong>frontend/</strong>, which is the B5 Evidence Console
          (read-only, GET-only). All write traffic in later M4 slices targets
          the Operations API at <code>backend_ops/</code>.
        </p>
      </header>

      <section className="ops-home__status" aria-label="Slice status">
        <h2>Milestone 4.1 — skeleton</h2>
        <ul className="ops-home__status-list">
          <li>No backend calls are made from this page.</li>
          <li>No demo-user identity is selected or sent.</li>
          <li>No incident data is fetched, rendered, or mutated.</li>
          <li>Sections below are placeholders for the next M4 slices.</li>
        </ul>
      </section>

      <section
        className="ops-home__placeholders"
        aria-label="Operator Console sections (placeholders)"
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
                  ? 'Wired — see header switcher.'
                  : 'Placeholder — not wired yet.'}
              </p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
