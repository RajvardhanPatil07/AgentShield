import "./controls.tsx";
import { startTour } from "./tour";
import { workspace } from "./workspace";
import { createClient } from "@supabase/supabase-js";
import { url, key } from "./config.js";

const client = createClient(url, key, { auth: { flowType: "pkce" } });
const redirectTo = location.origin + "/account";
const byId = (id) => document.getElementById(id);
const form = byId("credentials");
const status = byId("status");
const resetWorkspace = workspace(client, run, () => tour());
const query = new URLSearchParams(location.search);
const pairingKey = "agentshield-pairing";
let pending;
try {
  pending = JSON.parse(sessionStorage.getItem(pairingKey) || "null");
  sessionStorage.removeItem(pairingKey);
} catch {}
const pairing = query.has("origin")
  ? {
      origin: query.get("origin"),
      nonce: query.get("nonce"),
      name: query.get("name"),
      time: Date.now(),
    }
  : pending;
const { origin, nonce, name: deviceName } = pairing || {};
if (
  window.opener &&
  /^http:\/\/127\.0\.0\.1:[0-9]{1,5}$/.test(origin) &&
  /^[a-f0-9-]{36}$/.test(nonce) &&
  deviceName?.length <= 48 &&
  Date.now() - pairing.time < 600000
) {
  byId("source").textContent = deviceName + " · " + origin;
  byId("authorize").hidden = false;
  if (query.has("origin")) history.replaceState(null, "", "/account");
}
byId("cancel").onclick = () => window.close();
byId("approve").onclick = () =>
  run(byId("approve"), async () => {
    if (!window.opener || window.opener.closed)
      throw new Error("Return to the local app and retry.");
    const ticket = generation;
    const { data, error } = await client.rpc("shield_issue");
    if (ticket !== generation || !account) return;
    if (error) throw error;
    window.opener.postMessage({ nonce, code: data }, origin);
    window.close();
  });
let mode = "login",
  account,
  expiry,
  generation = 0,
  factor;
let signupEnabled = false, emailEnabled = false, allowRegistration = false;
fetch(url + "/auth/v1/settings", { headers: { apikey: key } })
  .then((response) => {
    if (!response.ok) throw Error();
    return response.json();
  })
  .then((settings) => {
    emailEnabled = settings.external?.email === true;
    allowRegistration = settings.disable_signup === false;
    byId("magic").hidden = mode !== "login" || !emailEnabled;
    signupEnabled =
      settings.disable_signup === false &&
      settings.external?.email === true &&
      !settings.external?.google;
    byId("signup").hidden = mode !== "login" || !signupEnabled;
    byId("google").hidden = byId("divider").hidden = !settings.external?.google;
    if (!signupEnabled && !settings.external?.google && !account)
      byId("notice").textContent =
        "Sign in with an existing account. You can explore cases and run the local app without an account.";
  })
  .catch(() => {
    status.textContent =
      "Could not load sign-in options. Refresh to try again.";
    byId("retry-auth").hidden = false;
  });
byId("retry-auth").onclick = () => location.reload();
byId("google").onclick = () =>
  run(byId("google"), async () => {
    if (!byId("authorize").hidden)
      sessionStorage.setItem(pairingKey, JSON.stringify(pairing));
    const { error } = await client.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo, queryParams: { prompt: "select_account" } },
    });
    if (error) throw error;
  });
byId("google").disabled = false;
byId("magic").onclick = () => {
  if (!form.email.reportValidity()) return;
  run(byId("magic"), async () => {
    const { error } = await client.auth.signInWithOtp({
      email: form.email.value.trim(),
      options: { emailRedirectTo: redirectTo, shouldCreateUser: allowRegistration },
    });
    if (error) throw error;
    form.reset();
    status.textContent = "Check your email. Open the sign-in link in this browser.";
  });
};
byId("signup").onclick = () => show("signup");
const titles = {
  signup: "Create your account",
  login: "Sign in to AgentShield",
  reset: "Reset your password",
  update: "Choose a new password",
};
function show(next) {
  mode = next;
  status.textContent = "";
  byId("heading").textContent = titles[mode];
  byId("submit").textContent = {
    signup: "Create account",
    login: "Sign in",
    reset: "Send reset link",
    update: "Save password",
  }[mode];
  byId("magic").hidden = mode !== "login" || !emailEnabled;
  form.password.disabled = mode === "reset";
  form.password.parentElement.hidden = form.password.disabled;
  byId("credentials").querySelector(".password-row").hidden =
    form.password.disabled;
  form.password.autocomplete =
    mode === "login" ? "current-password" : "new-password";
  form.password.minLength = mode === "login" ? 1 : 10;
  form.email.disabled = mode === "update";
  form.email.parentElement.hidden = form.email.disabled;
  byId("social").hidden = mode !== "login";
  byId("signup").hidden = mode !== "login" || !signupEnabled;
  form.password.value = "";
  byId("switch").hidden = mode === "login";
  byId("forgot").hidden = mode !== "login";
  byId("intro").textContent =
    mode === "signup"
      ? "Enter your email and a password with at least 10 characters. Confirm your email before signing in."
      : mode === "login"
        ? "Review activity on your paired devices."
        : mode === "reset"
          ? "Enter your account email to receive a reset link."
          : "Use at least 10 characters for your password.";
}
byId("switch").onclick = () => show("login");
byId("forgot").onclick = () => show("reset");
async function run(button, action) {
  button.disabled = true;
  status.textContent = "";
  try {
    await action();
  } catch (e) {
    status.textContent = e.message || "Unable to connect. Try again.";
  } finally {
    button.disabled = false;
  }
}
form.onsubmit = (e) => {
  e.preventDefault();
  run(byId("submit"), async () => {
    const email = form.email.value.trim(),
      password = form.password.value;
    const action = mode;
    const { error } = await (action === "reset"
      ? client.auth.resetPasswordForEmail(email, { redirectTo })
      : action === "signup"
        ? client.auth.signUp({
            email,
            password,
            options: { emailRedirectTo: redirectTo },
          })
        : action === "update"
          ? client.auth.updateUser({ password })
          : client.auth.signInWithPassword({ email, password }));
    if (error) throw error;
    form.reset();
    if (action === "update") {
      show("login");
      display((await client.auth.getSession()).data.session);
    }
    if (action === "reset" || action === "signup") {
      show("login");
      status.textContent = "Check your email for a link to continue.";
    }
  });
};
function hideCode() {
  byId("code").textContent = "";
  byId("pair").hidden = true;
  clearInterval(expiry);
}
document.addEventListener("portal-paired", hideCode);
byId("issue").onclick = () =>
  run(byId("issue"), async () => {
    hideCode();
    const ticket = generation;
    const { data, error } = await client.rpc("shield_issue");
    if (ticket !== generation || !account) return;
    if (error) throw error;
    document.dispatchEvent(new Event("portal-pair"));
    byId("pair").hidden = false;
    byId("code").textContent = data;
    byId("copy").textContent = "Copy code";
    const until = Date.now() + 300000;
    const tick = () => {
      const remaining = Math.ceil((until - Date.now()) / 1000);
      if (remaining <= 0) {
        hideCode();
        status.textContent =
          "Pairing code expired. Choose Pair device to generate another.";
        return;
      }
      byId("ttl").textContent =
        "Expires in " +
        Math.floor(remaining / 60) +
        ":" +
        String(remaining % 60).padStart(2, "0");
    };
    tick();
    expiry = setInterval(tick, 1000);
  });
byId("renew").onclick = () => byId("issue").click();
byId("copy").onclick = () =>
  run(byId("copy"), async () => {
    try {
      await navigator.clipboard.writeText(byId("code").textContent);
    } catch {
      throw Error("Select and copy the code manually.");
    }
    byId("copy").textContent = "Copied";
  });
byId("logout").onclick = () =>
  run(byId("logout"), async () => {
    const { error } = await client.auth.signOut({ scope: "local" });
    if (error) throw error;
  });
byId("everywhere").onclick = () =>
  run(byId("everywhere"), async () => {
    const { error } = await client.auth.signOut({ scope: "global" });
    if (error) throw error;
  });
byId("delete-account").onsubmit = (e) => {
  e.preventDefault();
  const confirmation = e.target.querySelector("input").value;
  run(e.target.querySelector("button"), async () => {
    if (!account || confirmation !== account.email)
      throw Error("Enter your exact account email.");
    if (!confirm("Delete this account and its remote history permanently?"))
      return;
    const { data, error } = await client.rpc("shield_delete_account", {
      confirmation,
    });
    if (error || !data)
      throw Error("Sign out and sign in again before deleting your account.");
    display(null);
    await client.auth.signOut({ scope: "local" });
    status.textContent = "Account deleted.";
  });
};
function clearSetup() {
  const form = byId("verify-setup");
  form.reset();
  form.hidden = true;
  form.querySelector("img").removeAttribute("src");
}
const accountTour = [
  ["#view-title", "See what your agents do", "AgentShield checks tool requests before they run. For example, an agent can read a private file and still be blocked from emailing it. This workspace shows decisions from your connected computers."],
  ["#issue", "Connect a computer", "Use Pair device to link the Python dashboard on your computer. It shares decision statuses and times. Messages, recipients and approval controls stay on your device."],
  ["#views [data-view=fleet]", "Manage access", "Devices shows which computers are connected. Revoke a device here to remove its access and delete its synced decisions."],
  ["#views [data-view=activity]", "Find a decision", "Use Activity to filter by device, date or decision. Look for blocked requests to see when AgentShield stepped in."],
  ["#views [data-view=alerts]", "Check what needs attention", "Alerts shows denied requests and devices that stopped reporting. Review the original request on the computer where it happened."],
];
const sampleStep = ["#sample", "Explore without connecting", "Select Try sample workspace to see a demo laptop and its decisions. You can switch back at any time without changing your devices."];
const workspaceTours = {
  overview: [...accountTour, sampleStep],
  fleet: [
    ["#issue", "Connect a device", "Choose Pair device to link a computer running the Python dashboard. Pairing is disabled while you explore sample data."],
    ["#refresh", "Check the latest contact", "Refresh updates the device list. If a computer is inactive, check that the local dashboard is open and Hybrid is enabled."],
    ["#devices article h2", "Identify this computer", "Use Rename to give a connected computer a recognizable name. Sample devices cannot be renamed."],
    ["#devices .danger", "Remove a connection", "Revoking removes access and deletes the device’s synced history. Switch to Local on the computer instead if you just want to pause syncing."],
    ["#fleet p", "Keep control on the device", "Your computer makes the decisions. This page lets you manage what it shares with your account."],
  ],
  activity: [
    ["#filter", "Look up a request", "Search for a device, date or decision. Only synced activity appears here."],
    ["#decision", "Narrow the results", "Choose Blocked to focus on requests that did not go through. Clear the search and select All decisions to see everything again."],
    ["#matches", "Read the matching history", "Check the result count, then use the device and timestamp to find the original request on that computer."],
  ],
  alerts: [
    ["#alerts > p", "Investigate an alert", "This list brings together blocked or denied requests and computers that stopped reporting. A block can mean the policy worked as intended."],
    ["#warnings > :first-child", "Start with the device", "For a blocked request, inspect the original action on that computer. For an inactive device, check the local app and its Hybrid connection."],
    ["#views [data-view=activity]", "Check the surrounding activity", "Open Activity and search for that device to see what happened before and after the alert."],
  ],
  settings: [
    ["#nickname", "Personalize your account", "Set a display name and choose Save profile. This does not rename any paired computers."],
    ["#appearance", "Choose a theme", "Choose light, dark or System to follow your device’s appearance."],
    ["#enroll", "Protect sign-in", "Manage your authenticator here. Keep a backup before turning on two-step sign-in."],
    ["#export-data", "Save a private copy", "Export your device list and synced decisions. The file contains account details, so store it privately."],
  ],
};
const sampleInstructions = {
  "#view-title": ["Explore the sample workspace", "The demo laptop shows fictional decisions. Your connected computers and their data are unchanged."],
  "#issue": ["Pairing is paused", "Exit the sample workspace from Overview before pairing your own computer."],
  "#views [data-view=fleet]": ["Inspect the demo laptop", "Open Devices to see when the demo laptop last reported. Sample devices cannot be renamed or revoked."],
  "#sample": ["Return to your devices", "Select Exit sample workspace when you finish exploring the demo laptop. Your own devices will appear again."],
  "#refresh": ["Return to live data", "Refresh leaves the sample workspace and reloads your connected devices."],
  "#devices article h2": ["Identify the sample device", "The demo laptop has fictional activity. Its name and access are fixed."],
  "#export-data": ["Export is paused", "Exit the sample workspace from Overview before exporting your own device list and decisions."],
};
let closeTour;
function tour(replay = false) {
  closeTour?.();
  const view = document.querySelector("#views [aria-current=page]").dataset.view;
  const key = "account:" + account.id + (view === "overview" ? "" : ":" + view);
  const sample = byId("sample").getAttribute("aria-pressed") === "true";
  const steps = workspaceTours[view].map(([selector, ...copy]) =>
    [selector, ...(sample && sampleInstructions[selector] || copy)]);
  closeTour = startTour(key, steps, replay);
}
byId("tour-replay").onclick = () => tour(true);

const target = byId("inbox-target");
const receipt = byId("inbox-send");
const result = byId("inbox-result");
let checkedTarget;
target.oninput = () => {
  checkedTarget = null;
  receipt.hidden = true;
  result.textContent = "";
};
async function inbox(action) {
  if (!account || !target.reportValidity()) return;
  const address = target.value;
  const ticket = generation;
  if (action === "send" && checkedTarget !== address) return;
  target.oninput();
  target.disabled = byId("inbox-check").disabled = receipt.disabled = true;
  try {
    const { data } = await client.auth.getSession();
    if (!data.session || ticket !== generation) return;
    const response = await fetch("/inbox", {
      method: "POST",
      headers: { Authorization: "Bearer " + data.session.access_token, "Content-Type": "application/json" },
      body: JSON.stringify({action, target: address}),
    });
    const body = await response.json();
    if (ticket !== generation) return;
    if (action === "check" && response.ok && body.result === "allowed") {
      checkedTarget = address;
      receipt.hidden = false;
      result.textContent = "Allowed. This matches your verified account. Nothing sent.";
    } else if (action === "send" && response.ok && body.result === "accepted") {
      result.textContent = "Accepted by the mail provider. Check your inbox or spam folder. Repeat requests in the same UTC hour reuse the same receipt.";
    } else {
      result.textContent = ({
        "preview-only": "Allowed. Your verified address matches. Delivery is off on this server, so nothing was sent.",
        blocked: "Blocked. Only your verified account can receive the test.",
        disabled: "Email delivery is not configured on this server. Nothing sent.",
        verify: "Confirm your email first.",
        mfa: "Complete two-step sign-in first.",
        login: "Sign in again to test your inbox.",
      })[body.result] || "Could not confirm the result. Check your inbox before retrying.";
    }
  } catch {
    if (ticket === generation) result.textContent = "Service unavailable. Check your inbox before retrying.";
  } finally {
    target.disabled = byId("inbox-check").disabled = receipt.disabled = false;
  }
}
byId("inbox-check").onclick = () => inbox("check");
receipt.onclick = () => inbox("send");

function display(session, verified = false) {
  generation++;
  hideCode();
  clearSetup();
  byId("verify-login").reset();
  account = session?.user;
  factor = account?.factors?.find(
    (f) => f.factor_type === "totp" && f.status === "verified",
  );
  const challenge = !!factor && !verified;
  const active = account && mode !== "update" && !challenge;
  byId("enroll").textContent = factor
    ? "Remove authenticator"
    : "Set up authenticator";
  if (account) status.textContent = "";
  byId("account").textContent = account?.email || "";
  byId("notice").hidden = !!account;
  target.value = active ? account.email || "" : "";
  target.oninput();
  byId("workspace").hidden = !active;
  byId("challenge").hidden = !challenge;
  byId("logout").hidden = !account;
  byId("auth").hidden = !!active || challenge;
  document.title = challenge ? "Verify sign-in · AgentShield" : titles[mode];
  closeTour?.();
  resetWorkspace(active ? account : null);
  if (active && byId("authorize").hidden) {
    const ticket = generation;
    const observer = new MutationObserver(ready);
    const fallback = setTimeout(ready, 3000);
    function ready() {
      observer.disconnect();
      clearTimeout(fallback);
      if (ticket === generation && !document.querySelector("dialog[open]")) tour();
    }
    observer.observe(byId("sync"), {childList: true});
    closeTour = () => { observer.disconnect(); clearTimeout(fallback); };
  }
  if (challenge) {
    const ticket = generation;
    setTimeout(async () => {
      try {
        const { data, error } = await client.auth.mfa.getAuthenticatorAssuranceLevel();
        if (ticket !== generation) return;
        if (error) throw error;
        if (data?.currentLevel === "aal2") display(session, true);
      } catch {
        if (ticket === generation) status.textContent = "Session unavailable. Sign out and sign in again.";
      }
    }, 0);
  }
}
byId("enroll").onclick = () =>
  run(byId("enroll"), async () => {
    const ticket = generation;
    if (factor) {
      if (
        factor.status === "verified" &&
        !confirm("Remove two-step sign-in from your account?")
      )
        return;
      const { error } = await client.auth.mfa.unenroll({ factorId: factor.id });
      if (error) throw error;
      clearSetup();
      factor = null;
      byId("enroll").textContent = "Set up authenticator";
      return;
    }
    const { data, error } = await client.auth.mfa.enroll({
      factorType: "totp",
    });
    if (ticket !== generation) return;
    if (error) throw error;
    factor = data;
    byId("verify-setup").querySelector("img").src = data.totp.qr_code;
    byId("verify-setup").hidden = false;
    byId("enroll").textContent = "Discard setup";
  });
byId("cancel-setup").onclick = () => byId("enroll").click();
for (const id of ["verify-login", "verify-setup"]) {
  const verification = byId(id);
  verification.onsubmit = (e) => {
    e.preventDefault();
    run(verification.querySelector("button"), async () => {
      const { error } = await client.auth.mfa.challengeAndVerify({
        factorId: factor.id,
        code: verification.querySelector("input").value,
      });
      if (error)
        throw Error(
          "Verification failed. Enter a new code from your authenticator.",
        );
      display((await client.auth.getSession()).data.session, true);
    });
  };
}
client.auth.onAuthStateChange((event, session) => {
  if (event === "MFA_CHALLENGE_VERIFIED") return;
  if (event === "PASSWORD_RECOVERY") show("update");
  if (event === "SIGNED_OUT") {
    form.reset();
    show("login");
  }
  if (
    (event === "SIGNED_IN" || event === "USER_UPDATED") &&
    session?.user.id === account?.id
  )
    return;
  if (event !== "TOKEN_REFRESHED") display(session);
});
if (query.has("error") || location.hash.startsWith("#error=")) {
  history.replaceState(null, "", "/account");
  status.textContent = "Sign-in was cancelled or expired. Please try again.";
}

const clip = byId("rocket");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
function syncMotion() {
  if (
    reduced.matches ||
    navigator.connection?.saveData ||
    document.hidden ||
    byId("auth").hidden
  ) {
    clip.pause();
    return;
  }
  if (!clip.src) clip.src = clip.dataset.src;
  clip.muted = true;
  clip.play().catch(() => {});
}
clip.addEventListener("error", () => {
  if (clip.getAttribute("src") !== clip.dataset.fallback) {
    clip.src = clip.dataset.fallback;
    syncMotion();
  } else {
    clip.removeAttribute("src");
  }
});
reduced.addEventListener("change", syncMotion);
document.addEventListener("visibilitychange", syncMotion);
new MutationObserver(syncMotion).observe(byId("auth"), {
  attributes: true,
  attributeFilter: ["hidden"],
});
syncMotion();
