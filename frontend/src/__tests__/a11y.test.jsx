import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import { axe, toHaveNoViolations } from 'jest-axe';
import { MemoryRouter } from 'react-router';
import EmptyState from '../components/EmptyState.jsx';
import PlatformBadge from '../components/PlatformBadge.jsx';
import VerificationBadge from '../components/VerificationBadge.jsx';
import { LogoMark } from '../components/Logo.jsx';

expect.extend(toHaveNoViolations);

describe('a11y smoke', () => {
  it('EmptyState has no obvious violations', async () => {
    const { container } = render(
      <EmptyState title="Nothing yet" hint="Hint text." />
    );
    expect(await axe(container)).toHaveNoViolations();
  });

  it('PlatformBadge has no obvious violations', async () => {
    const { container } = render(<PlatformBadge platform="N64" />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it('VerificationBadge has no obvious violations', async () => {
    const { container } = render(
      <VerificationBadge status="verified_nointro" />
    );
    expect(await axe(container)).toHaveNoViolations();
  });

  it('LogoMark exposes itself as decorative', async () => {
    const { container } = render(
      <MemoryRouter>
        <LogoMark size={32} />
      </MemoryRouter>
    );
    expect(await axe(container)).toHaveNoViolations();
  });
});
