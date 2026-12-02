import React, { useEffect, useRef } from 'react';
import Plotly from 'plotly.js-dist-min';

interface PlotlyChartProps {
  data: any[];
  layout?: Record<string, any>;
  darkMode?: boolean;
  height?: number;
  exportFilename?: string;
  className?: string;
}

export const PlotlyChart: React.FC<PlotlyChartProps> = ({
  data,
  layout = {},
  darkMode = false,
  height = 360,
  exportFilename = 'oncolab_figure',
  className = '',
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const bg = darkMode ? '#0f172a' : '#ffffff';
    const fg = darkMode ? '#e2e8f0' : '#0f172a';
    const grid = darkMode ? '#1e293b' : '#e2e8f0';

    const mergedLayout: Record<string, any> = {
      paper_bgcolor: bg,
      plot_bgcolor: bg,
      font: { color: fg, family: 'Inter, -apple-system, sans-serif', size: 11.5 },
      margin: { l: 55, r: 22, t: 38, b: 46 },
      height,
      ...layout,
      xaxis: {
        gridcolor: grid,
        zerolinecolor: grid,
        ...(layout.xaxis || {}),
      },
      yaxis: {
        gridcolor: grid,
        zerolinecolor: grid,
        ...(layout.yaxis || {}),
      },
    };

    const config: Record<string, any> = {
      responsive: true,
      displaylogo: false,
      toImageButtonOptions: {
        format: 'svg',
        filename: exportFilename,
        scale: 2,
      },
      modeBarButtonsToRemove: ['lasso2d'],
    };

    Plotly.react(el, data, mergedLayout, config);

    const handleResize = () => {
      if (containerRef.current) {
        Plotly.Plots.resize(containerRef.current);
      }
    };
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
    };
  }, [data, layout, darkMode, height, exportFilename]);

  useEffect(() => {
    const el = containerRef.current;
    return () => {
      if (el) {
        Plotly.purge(el);
      }
    };
  }, []);

  return <div ref={containerRef} className={`w-full ${className}`} style={{ minHeight: height }} />;
};
