// Adapted from PinUI Liquid Tabs (https://pinui.xyz/r/liquid-tabs.json).
// The lab controls the active value. CSS handles the slide in the offline bundle.
import { useCallback, useLayoutEffect, useRef, useState } from "react";
import "./liquid-tabs.css";

type Props = {
  label: string;
  visibleTabs: string[];
  active: string;
  selectTab: (key: string) => void;
  disabled?: boolean;
};

export default function LiquidTabs({label, visibleTabs, active, selectTab, disabled}: Props) {
  const rootRef = useRef<HTMLElement>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [blob, setBlob] = useState<{ x: number; w: number } | null>(null);

  const measure = useCallback(() => {
    const root = rootRef.current;
    const el = tabRefs.current[active];
    if (!root || !el) return;
    const r = root.getBoundingClientRect();
    const t = el.getBoundingClientRect();
    setBlob({ x: t.left - r.left - root.clientLeft, w: t.width });
  }, [active]);

  useLayoutEffect(() => {
    measure();
    const ro = new ResizeObserver(measure);
    if (rootRef.current) ro.observe(rootRef.current);
    Object.values(tabRefs.current).forEach((el) => el && ro.observe(el));
    return () => ro.disconnect();
  }, [measure]);

  return (
    <nav className="tabs pltabs" aria-label={label} ref={rootRef}>
      {blob && <span aria-hidden="true" className="pltabs__blob"
        style={{ transform: `translateX(${blob.x}px)`, width: blob.w }} />}
      {visibleTabs.map((key, index) => (
        <button key={key} disabled={disabled} aria-pressed={key === active}
          ref={(el) => { tabRefs.current[key] = el; }}
          onClick={() => selectTab(key)}
          onKeyDown={(e) => {
            if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
            e.preventDefault();
            const next = (index + (e.key === "ArrowRight" ? 1 : -1) + visibleTabs.length) % visibleTabs.length;
            selectTab(visibleTabs[next]);
            tabRefs.current[visibleTabs[next]]?.focus();
          }}>
          {key}
        </button>
      ))}
    </nav>
  );
}
