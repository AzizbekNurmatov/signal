/**
 * Centralized chart & JS-accessible design tokens matching CSS custom properties in index.css.
 */
export const TOKENS = {
  bg: {
    canvas: '#0A0A0B',
    surface: '#111113',
    elevated: '#161619',
  },
  border: {
    subtle: 'rgba(255, 255, 255, 0.06)',
    default: 'rgba(255, 255, 255, 0.09)',
  },
  text: {
    primary: '#F3F3F5',
    secondary: '#A1A1AA',
    tertiary: '#71717A',
  },
  chart: {
    primary: '#818CF8', // muted indigo
    primarySoft: 'rgba(129, 140, 248, 0.22)',
    secondary: '#27272A', // neutral zinc
    grid: 'rgba(255, 255, 255, 0.045)',
    axis: '#71717A',
    tooltipBg: '#141417',
    tooltipBorder: 'rgba(255, 255, 255, 0.1)',
  },
} as const;

export const CHART_TOOLTIP_STYLE = {
  backgroundColor: TOKENS.chart.tooltipBg,
  border: `1px solid ${TOKENS.chart.tooltipBorder}`,
  borderRadius: '6px',
  fontSize: '12px',
  color: TOKENS.text.primary,
  boxShadow: '0 8px 24px rgba(0, 0, 0, 0.55)',
  padding: '8px 10px',
} as const;
