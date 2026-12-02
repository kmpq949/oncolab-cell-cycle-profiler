import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import App from './App';
import { POPULATION_COLORS } from './types/api';

vi.mock('plotly.js-dist-min', () => ({
  default: {
    react: vi.fn(),
    purge: vi.fn(),
    Plots: { resize: vi.fn() },
  },
}));

describe('OncoLab Studio App Shell', () => {
  it('renders application title, RUO badge, workflow steps, and supports dark mode & navigation', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation((url: string) => {
        if (url.includes('/api/health')) {
          return Promise.resolve({ ok: true, json: async () => ({ status: 'ok', version: '0.3.1', scientific_limitations: [] }) });
        }
        return Promise.resolve({ ok: true, json: async () => [] });
      })
    );

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText(/OncoLab Studio — Cell Cycle & Apoptosis Profiler/i)).toBeInTheDocument();
    });

    expect(screen.getAllByText(/Research Use Only/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/1\. Import/i)).toBeInTheDocument();
    expect(screen.getByText(/4\. Gating & Classification/i)).toBeInTheDocument();
    expect(screen.getByText(/7\. Export/i)).toBeInTheDocument();
    expect(screen.getByText(/3D Organoid PDO Assay/i)).toBeInTheDocument();

    // Toggle dark mode cleanly
    const themeBtn = screen.getByTitle(/Toggle Light \/ Dark Mode/i);
    fireEvent.click(themeBtn);
    expect(document.documentElement.classList.contains('dark')).toBe(true);
    fireEvent.click(themeBtn);
    expect(document.documentElement.classList.contains('dark')).toBe(false);

    // Navigate to Export Center and confirm OncoLab Module Manifest link is rendered
    fireEvent.click(screen.getByText(/Export Center & History/i));
    await waitFor(() => {
      expect(screen.getByText(/Inspect OncoLab Module Manifest/i)).toBeInTheDocument();
    });
  });

  it('enforces standard scientific population color palette', () => {
    expect(POPULATION_COLORS['G0/G1']).toBe('#2563eb');
    expect(POPULATION_COLORS.S).toBe('#16a34a');
    expect(POPULATION_COLORS.G2).toBe('#ea580c');
    expect(POPULATION_COLORS.M).toBe('#9333ea');
    expect(POPULATION_COLORS['Apoptotic (CC3+)']).toBe('#dc2626');
    expect(POPULATION_COLORS.Polyploid).toBe('#92400e');
  });
});
