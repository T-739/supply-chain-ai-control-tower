import type { Metadata } from 'next';
import type { ReactNode } from 'react';

import { DemoUserSwitcher } from '@/components/DemoUserSwitcher';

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
            <DemoUserSwitcher />
          </header>
          <main className="ops-shell__main">{children}</main>
          <footer className="ops-shell__footer">
            Operator Console · separate from B5 Evidence Console (frontend/)
          </footer>
        </div>
      </body>
    </html>
  );
}
