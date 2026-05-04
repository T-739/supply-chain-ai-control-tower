/**
 * DecisionWorkspaceShell — placeholder panels for the write
 * surfaces still to land in M4.
 *
 * Audit-timeline panel was removed in M4.6 once the real read
 * surface (`AuditTimeline`) shipped. The remaining placeholders
 * cover the *write* steps (Human decision, Run Recommendation),
 * which intentionally stay placeholders in M4.6 — no write
 * controls, no fake recommendation data.
 */

type Panel = {
  title: string;
  slice: string;
  description: string;
  notes: string[];
};

const PANELS: Panel[] = [
  {
    title: 'Human decision',
    slice: 'M4.7',
    description:
      'Operator signs APPROVE / REJECT / OVERRIDE / REQUEST_MORE_INFO against the policy decision. Rationale is required for REJECT and OVERRIDE.',
    notes: [
      'Identity comes from the demo user switcher in the header (X-Demo-User-Email) — see ADR-005.',
      'M4.7 wires the form and the POST /ops/incidents/{id}/human-decision call.',
      'No write controls are rendered in M4.6.',
    ],
  },
  {
    title: 'Recommendation',
    slice: 'M4.8',
    description:
      'Latest governed recommendation for this incident: action candidates, rule chain, retrieval evidence, and the policy decision route.',
    notes: [
      'Backend has POST /ops/incidents/{id}/run-recommendation but no GET for the latest run-pair yet — adding a read route is a future backend slice (e.g. GET /ops/incidents/{id}/recommendations/latest).',
      'M4.8 ships the trigger button and result rendering once that contract is decided.',
      'No fake recommendation rows are shown here.',
    ],
  },
];

export function DecisionWorkspaceShell() {
  return (
    <section
      className="decision-shell"
      aria-label="Decision workspace (placeholders)"
    >
      <header className="decision-shell__header">
        <h2>Decision workspace</h2>
        <p className="decision-shell__lede">
          The two remaining write surfaces for this incident — signing a
          human decision and running a fresh recommendation — are still
          placeholders. Each panel below states which slice ships the real
          control. No fake data, no write controls today.
        </p>
      </header>
      <ul className="decision-shell__panels">
        {PANELS.map((p) => (
          <li className="decision-shell__panel" key={p.title}>
            <div className="decision-shell__panel-head">
              <h3 className="decision-shell__panel-title">{p.title}</h3>
              <span className="decision-shell__panel-slice">{p.slice}</span>
            </div>
            <p className="decision-shell__panel-desc">{p.description}</p>
            <ul className="decision-shell__panel-notes">
              {p.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}
