import React, { useLayoutEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import { springValue } from "motion";
import { MotionConfig } from "motion/react";
import MagneticButtonDemo from "./components/magnetic-button-demo";
import { MagneticButton } from "./components/ui/magnetic-button";

// Retain each native link, including its download attribute and existing listeners.
function LinkSlot({ link }: { link: HTMLAnchorElement }) {
  const slot = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    slot.current!.append(link);
  }, [link]);
  return <span ref={slot} style={{ display: "contents" }} />;
}

function enhance(link: HTMLAnchorElement) {
  const host = document.createElement("div");
  host.className = "magnetic-host";
  link.before(host);
  const root = createRoot(host);
  root.render(
    <MagneticButton maxDistance={link.matches(".get") ? 7 : 12}>
      <LinkSlot link={link} />
    </MagneticButton>,
  );
  return () => {
    host.before(link);
    root.unmount();
    host.remove();
  };
}

// Native summaries must stay directly inside details. Track the pointer on
// the existing controls so menus, dynamically rendered actions and forms keep focus.
function magneticControls() {
  const selector = [
    "site-nav summary", "site-nav a:not(.get)", "#nav-toggle",
    "button.primary", ".btn.highlight", ".btn.primary", "#approve", ".story-next",
    "#send-review", "#check-download", "#reject", "#cancel-setup",
    "#downloads .actions a.btn", "#library .pages button.btn",
  ].join(",");
  const controller = new AbortController();
  const { signal } = controller;
  const spring = { stiffness: 150, damping: 25, mass: 0.1 };
  const x = springValue<number>(0, spring);
  const y = springValue<number>(0, spring);
  let active: HTMLElement | null = null;
  function update() {
    active?.style.setProperty("translate", `${x.get()}px ${y.get()}px`);
  }
  x.on("change", update);
  y.on("change", update);
  function release() {
    x.set(0);
    y.set(0);
  }
  function reset() {
    active?.removeEventListener("pointerleave", release);
    active?.style.removeProperty("translate");
    active = null;
    x.jump(0);
    y.jump(0);
  }
  document.addEventListener("pointermove", event => {
    if (event.pointerType !== "mouse" || !(event.target instanceof Element)) return;
    const item = event.target.closest<HTMLElement>(selector);
    if (!item || item.closest(".magnetic-host") || item.matches(":disabled")) return;
    if (active !== item) {
      reset();
      active = item;
      item.addEventListener("pointerleave", release);
    }
    const rect = item.getBoundingClientRect();
    const dx = (event.clientX - rect.left - rect.width / 2) * .8;
    const dy = (event.clientY - rect.top - rect.height / 2) * .8;
    const limit = item.closest("site-nav") ? 5 : 7;
    const factor = limit / Math.max(limit, Math.hypot(dx, dy));
    x.set(dx * factor);
    y.set(dy * factor);
  }, { signal });
  window.addEventListener("blur", reset, { signal });
  document.addEventListener("keydown", reset, { signal });
  window.addEventListener("scroll", reset, { signal, passive: true });
  return () => {
    controller.abort();
    reset();
    x.destroy();
    y.destroy();
  };
}

const demo = document.getElementById("magnetic-demo");
if (demo) {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  createRoot(demo).render(
    <MotionConfig reducedMotion="user">
      <div onMouseMoveCapture={event => {
        if (reduced.matches) event.stopPropagation();
      }}>
        <MagneticButtonDemo />
      </div>
    </MotionConfig>,
  );
} else {
  const enabled = matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)");
  const selectors = "site-nav a.get, #home .entry a.btn, #send-demo .actions a.btn, #downloads a[download]";
  let restore: Array<() => void> = [];
  function sync() {
    restore.forEach(reset => reset());
    restore = [];
    if (enabled.matches) {
      restore = Array.from(document.querySelectorAll<HTMLAnchorElement>(selectors), enhance);
      restore.push(magneticControls());
    }
  }
  enabled.addEventListener("change", sync);
  sync();
}
