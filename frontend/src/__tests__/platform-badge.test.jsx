// A badge whose name is still loading keeps its space, hidden, so a table
// row doesn't grow when the name arrives (Lighthouse's layout shift).
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render } from '@testing-library/react';

import PlatformBadge from '../components/PlatformBadge.jsx';

afterEach(cleanup);

describe('PlatformBadge', () => {
  it('shows the name', () => {
    const { container } = render(<PlatformBadge platform="NES" />);
    expect(container.textContent).toBe('NES');
    expect(container.firstChild.className).not.toContain('invisible');
  });

  it('draws nothing without a name', () => {
    const { container } = render(<PlatformBadge platform={null} />);
    expect(container.firstChild).toBeNull();
  });

  it('keeps its space, hidden from everyone, while the name loads', () => {
    const { container } = render(<PlatformBadge platform={undefined} reserve />);
    const badge = container.firstChild;
    expect(badge.className).toContain('invisible');
    expect(badge.getAttribute('aria-hidden')).toBe('true');
  });
});
