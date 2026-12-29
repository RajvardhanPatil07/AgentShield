import { defineTheme } from "@astryxdesign/core/theme";
import { neutralTheme as importedTheme } from "@astryxdesign/theme-neutral/built";

export const orchidTheme = defineTheme({
  name: "orchid",
  extends: importedTheme,
  tokens: {
    "--font-family-body": "Inter, system-ui, sans-serif",
    "--font-family-heading": "Inter, system-ui, sans-serif",
    "--color-background-body": ["#f8f7fc", "#1c1829"],
    "--color-background-surface": ["#efedf8", "#241e34"],
    "--color-background-card": ["#ffffff", "#2c253e"],
    "--color-accent": ["#7950df", "#b59aff"],
    "--color-accent-muted": ["#e8dfff", "#41305f"],
    "--color-text-primary": ["#281f40", "#f6f3ff"],
    "--color-text-secondary": ["#695f7c", "#b9aecf"],
    "--color-text-accent": ["#693bc9", "#c7aeff"],
    "--color-text-success": ["#087358", "#69e2bf"],
    "--color-text-warning": ["#895116", "#ffce89"],
    "--color-text-error": ["#b52a58", "#ff8db1"],
    "--color-border": ["#dcd6ea", "#443957"],
  },
});
