import "./controls.tsx";
import { workspace } from "./workspace";
import { createClient } from "@supabase/supabase-js";
import { url, key } from "./config.js";

const client = createClient(url, key, { auth: { flowType: "pkce" } });
const redirectTo = location.origin + "/account";
const byId = (id) => document.getElementById(id);
const form = byId("credentials");
const status = byId("status");
const resetWorkspace = workspace(client, run);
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
let signupEnabled = false;
fetch(url + "/auth/v1/settings", { headers: { apikey: key } })
  .then((response) => {
    if (!response.ok) throw Error();
    return response.json();
  })
  .then((settings) => {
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
  byId("workspace").hidden = !active;
  byId("challenge").hidden = !challenge;
  byId("logout").hidden = !account;
  byId("auth").hidden = !!active || challenge;
  document.title = challenge ? "Verify sign-in · AgentShield" : titles[mode];
  resetWorkspace(active ? account : null);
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
