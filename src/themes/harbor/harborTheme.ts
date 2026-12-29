import {defineTheme} from '@astryxdesign/core/theme';
import {neutralTheme as importedTheme} from '@astryxdesign/theme-neutral/built';

export const harborTheme = defineTheme({
  name: 'harbor',
  extends: importedTheme,
  tokens: {
    "--font-family-body": "Inter, system-ui, sans-serif",
    "--font-family-heading": "Inter, system-ui, sans-serif",
    '--color-background-body': ['#e4effc','#000000'],
    '--color-background-surface': ['#f9fcff','#090909'],
    '--color-background-card': ['#ffffff','#121212'],
    '--color-accent': ['#1261cc','#aed5ff'],
    '--color-accent-muted': ['#cde4ff','#25272a'],
    '--color-text-primary': ['#112947','#f5f5f7'],
    '--color-text-secondary': ['#445f80','#b4b4bb'],
    '--color-text-accent': ['#0857b7','#a6ceff'],
    '--color-text-success': ['#00735b','#7de2c6'],
    '--color-text-warning': ['#955200','#ffd28e'],
    '--color-text-error': ['#b13551','#ffacbc'],
    '--color-border': ['#c1d5ec','#333335'],
  },
});
