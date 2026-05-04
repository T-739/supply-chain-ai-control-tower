/**
 * DecisionWorkspaceShell — remaining placeholder panels.
 *
 * Audit-timeline panel was removed in M4.6 (real surface lives in
 * `AuditTimeline`). Human-decision panel was removed in M4.7 (real
 * surface lives in `HumanDecisionPanel`). The shell now carries
 * only the Recommendation placeholder — that surface is gated on
 * a future backend recommendation read contract and the M4.8 UI.
 */

type Panel = {
  title: string;
  slice: string;
  description: string;
  notes: string[];
};

const PANELS: Panel[] = [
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
          One write surface for this incident is still a placeholder:
          running a fresh recommendation. The panel below states which
          slice ships the real control. No fake data, no write controls
          today.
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
