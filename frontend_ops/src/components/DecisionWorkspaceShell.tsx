/**
 * DecisionWorkspaceShell — M4.5.
 *
 * Visual placeholder for the panels that the rest of M4 will fill
 * in. Mounts inside the Incident Detail page below the event
 * history. Shows the operator the *shape* of the decision workspace
 * (what data will appear, where, and which actions will be
 * available) without inventing any of it.
 *
 * Hard rule: NO recommendation data, NO write actions, NO buttons
 * that call write routes. Each panel says explicitly which slice
 * lands the real surface. M4.5 deliberately does not add a backend
 * recommendation read route — see slice prompt.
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
  {
    title: 'Human decision',
    slice: 'M4.7',
    description:
      'Operator signs APPROVE / REJECT / OVERRIDE / REQUEST_MORE_INFO against the policy decision. Rationale is required for REJECT and OVERRIDE.',
    notes: [
      'Identity comes from the demo user switcher in the header (X-Demo-User-Email) — see ADR-005.',
      'M4.7 wires the form and the POST /ops/incidents/{id}/human-decision call.',
      'No write controls are rendered in M4.5.',
    ],
  },
  {
    title: 'Audit timeline',
    slice: 'M4.6',
    description:
      'Append-only chronological view of every event, status transition, recommendation run, and signed decision for this incident.',
    notes: [
      'Backend already exposes GET /ops/incidents/{id}/audit (read-only, append-only enforced by DB trigger).',
      'M4.6 renders the timeline; M4.5 deliberately does not call this endpoint to keep the slice scope tight.',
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
          Below is the shape of the operator decision surface for this
          incident. Recommendation, signed-decision, and audit panels are
          intentionally placeholders in M4.5 — no fake data, no write
          controls. Each panel states which slice ships the real surface.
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
