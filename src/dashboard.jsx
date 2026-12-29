import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';
import {Theme} from '@astryxdesign/core/theme';
import {Button} from '@astryxdesign/core/Button';
import {Stack} from '@astryxdesign/core/Stack';
import {themes, defaultThemeSlug} from '../astryx-themes';
import {createRoot} from 'react-dom/client';
import {useState} from 'react';
import {createPortal, flushSync} from 'react-dom';
import './dashboard.css';
import './black.css';

function initialMode() {
  try {
    if (localStorage.getItem('agentshield.appearance') === 'light') return 'light';
  } catch {}
  return 'dark';
}

function Dashboard() {
  const [mode, setMode] = useState(initialMode);
  const dark = mode === 'dark';
  function switchMode() {
    const next = dark ? 'light' : 'dark';
    setMode(next);
    try { localStorage.setItem('agentshield.appearance', next); } catch {}
  }
  return <Theme theme={themes[defaultThemeSlug]} mode={mode}>
      {createPortal(
        <Button size="sm" variant="ghost" label={dark ? 'Light mode' : 'Dark mode'}
          icon={<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
            {dark ? <><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></> :
              <path d="M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z"/>}
          </svg>} onClick={switchMode}/>,
        document.querySelector('#appearance')
      )}
      <Stack direction="horizontal" gap={2} align="center">
        <Button label="Refresh" onClick={() => localConsole.open()} />
        <Button label="Sample inbox" variant="primary" href="#workspace" />
      </Stack>
  </Theme>;
}
flushSync(() => createRoot(document.querySelector('#overview-actions')).render(<Dashboard/>));
