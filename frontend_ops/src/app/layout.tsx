import type { Metadata } from 'next';
import type { ReactNode } from 'react';

import './globals.css';

export const metadata: Metadata = {
  title: 'Supply Chain AI Control Tower · Operator Console',
  description:
    'Write-enabled Operator Console for supervised supply-chain exception handling. Incident-driven decision workspace, not a chatbot.',
};

export default function RootLayout({
  children,
}: {
  children: ReactNode;
}) {
  return (
    <html lang="en">
      <body>
        <div className="ops-shell">
          <header className="ops-shell__header">
            <div className="ops-shell__brand">
              <span className="ops-shell__brand-line-1">
                Supply Chain AI Control Tower
              </span>
              <span className="ops-shell__brand-line-2">
                Operator Console · supervised exception handling
              </span>
            </div>
            <div className="ops-shell__user-slot" aria-label="Demo user (placeholder)">
              <span className="ops-shell__user-slot-label">Demo user</span>
              <span className="ops-shell__user-slot-value">— not wired —</span>
            </div>
          </header>
          <main className="ops-shell__main">{children}</main>
          <footer className="ops-shell__footer">
            M4.1 skeleton · separate from B5 Evidence Console (frontend/)
          </footer>
        </div>
      </body>
    </html>
  );
}
