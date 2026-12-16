/**
 * Centralized light-theme chart & JS-accessible design tokens.
 */
export const TOKENS = {
  bg: {
    canvas: '#F5F6FA',
    surface: 'rgba(255, 255, 255, 0.82)',
  },
  border: {
    subtle: 'rgba(15, 23, 42, 0.07)',
    default: 'rgba(15, 23, 42, 0.11)',
  },
  text: {
    primary: '#0F172A',
    secondary: '#475569',
    tertiary: '#64748B',
  },
  chart: {
    primary: '#4F46E5', // restrained indigo
    primarySoft: 'rgba(79, 70, 229, 0.16)',
    secondary: '#CBD5E1', // soft cool slate
    grid: 'rgba(15, 23, 42, 0.06)',
    axis: '#64748B',
    tooltipBg: 'rgba(255, 255, 255, 0.96)',
    tooltipBorder: 'rgba(15, 23, 42, 0.10)',
  },
} as const;

export const CHART_TOOLTIP_STYLE = {
  backgroundColor: TOKENS.chart.tooltipBg,
  border: `1px solid ${TOKENS.chart.tooltipBorder}`,
  borderRadius: '8px',
  fontSize: '12px',
  color: TOKENS.text.primary,
  boxShadow: '0 10px 28px -8px rgba(15, 23, 42, 0.14), 0 2px 6px rgba(15, 23, 42, 0.05)',
  padding: '8px 11px',
} as const;
