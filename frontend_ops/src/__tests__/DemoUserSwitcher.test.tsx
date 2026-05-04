import { describe, expect, it } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { DemoUserSwitcher } from '@/components/DemoUserSwitcher';
import { DEMO_USER_STORAGE_KEY } from '@/lib/demoUsers';

describe('DemoUserSwitcher', () => {
  it('renders the three seeded users in the dropdown', () => {
    render(<DemoUserSwitcher />);
    const select = screen.getByRole('combobox') as HTMLSelectElement;
    const optionTexts = Array.from(select.options).map((o) => o.textContent);
    expect(optionTexts).toEqual([
      'Ops Manager (Demo) — OPS_MANAGER',
      'Approver (Demo) — APPROVER',
      'Admin (Demo) — ADMIN',
    ]);
  });

  it('persists a new selection to localStorage', async () => {
    const user = userEvent.setup();
    render(<DemoUserSwitcher />);
    const select = screen.getByRole('combobox') as HTMLSelectElement;

    await user.selectOptions(select, 'approver@example.com');

    await waitFor(() => {
      expect(window.localStorage.getItem(DEMO_USER_STORAGE_KEY)).toBe(
        'approver@example.com',
      );
    });
    expect(select.value).toBe('approver@example.com');
  });

  it('hydrates from a stored email on mount', async () => {
    window.localStorage.setItem(DEMO_USER_STORAGE_KEY, 'admin@example.com');
    render(<DemoUserSwitcher />);
    const select = screen.getByRole('combobox') as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe('admin@example.com'));
  });

  it('falls back to the default when the stored email is unknown', async () => {
    window.localStorage.setItem(DEMO_USER_STORAGE_KEY, 'stranger@example.com');
    render(<DemoUserSwitcher />);
    const select = screen.getByRole('combobox') as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe('ops_manager@example.com'));
    // The mount effect rewrites stale storage to the resolved value.
    expect(window.localStorage.getItem(DEMO_USER_STORAGE_KEY)).toBe(
      'ops_manager@example.com',
    );
  });
});
