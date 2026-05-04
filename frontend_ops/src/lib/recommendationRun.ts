/**
 * Pure helpers for the Run Recommendation panel (M4.8).
 *
 * Kept separate from the React component so the small description
 * helpers stay unit-testable in M4.9.
 */

import type { PolicyRoute } from './opsSchemas';

/**
 * Short, honest description of what each `policy_decision.route`
 * means in the v0.1 product. AUTO_EXECUTE and HUMAN_REQUIRED are
 * the only two routes the backend's `PolicyRouteSchema` allows;
 * `policy_decisions.route` is constrained at the schema layer.
 *
 * Important: AUTO_EXECUTE here is the routing decision, NOT
 * permission to execute. Action execution is M5; v0.1 does NOT
 * execute any action regardless of route.
 */
export function policyRouteDescription(route: PolicyRoute): string {
  switch (route) {
    case 'AUTO_EXECUTE':
      return 'Routed for automatic execution (action execution itself is M5; v0.1 does not execute).';
    case 'HUMAN_REQUIRED':
      return 'Routed to a human signer. Use the Human decision panel to APPROVE / REJECT / OVERRIDE.';
  }
}
