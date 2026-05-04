/**
 * Incident detail route — `/incidents/{incidentId}` (M4.5).
 *
 * The fetch happens inside the `IncidentDetail` client component,
 * not at request time on the server, so this page does not need
 * the Operations API to be running for `next build` to succeed.
 *
 * `dynamic = 'force-dynamic'` keeps Next.js from trying to
 * pre-render every possible incident id at build time. There is no
 * `generateStaticParams` and there should not be one — the set of
 * incident ids is the live operations DB.
 */

import { IncidentDetail } from '@/components/IncidentDetail';

export const dynamic = 'force-dynamic';

export default function IncidentDetailPage({
  params,
}: {
  params: { incidentId: string };
}) {
  return <IncidentDetail incidentId={params.incidentId} />;
}
