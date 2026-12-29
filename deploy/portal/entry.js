// Older installers open the root URL for pairing. Preserve the callback verbatim.
const params = new URLSearchParams(location.search);
if (params.has("origin") || params.has("code") || params.has("error") ||
    /^#(access_token|error)=/.test(location.hash)) {
  location.replace("/account" + location.search + location.hash);
}
