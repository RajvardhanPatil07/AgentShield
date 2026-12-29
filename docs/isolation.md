# Isolated text analysis

`agentshield.isolated` provides a narrow `analyze(text)` operation for
untrusted text. It returns only `word_count` and `character_count`; the text is
passed to a fixed Python worker over stdin. The worker does not evaluate input,
invoke a shell, or expose the text in errors or output. Input is limited to
64 KiB, each child process has a three second timeout, and worker output is
limited to 4 KiB.

The module is opt-in and is not wired into the gateway or API. A trusted host
can call it after its normal gateway decision:

```python
from agentshield.isolated import analyze, available

if available():
    summary = analyze(untrusted_text)
else:
    # Keep the existing deny or review path.
    summary = None
```

`available()` checks for macOS `sandbox-exec` or Linux `bwrap` and launches a
benign probe. The probe creates a temporary sentinel file outside the child
namespace and a loopback listener in the host. The child must be unable to
read the sentinel and unable to connect to the listener. A missing sandbox,
failed probe, timeout, or malformed result disables analysis. The same OS
sandbox is applied to the analysis worker after the check.

On Linux, `bwrap` runs with all namespaces unshared, a private `/tmp`, and
read-only system runtime paths. On macOS, `sandbox-exec` uses a deny-by-default
profile and grants reads only to Python runtime paths. macOS has deprecated
`sandbox-exec`; availability therefore depends on the host providing it and
accepting the generated profile. Linux hosts must permit Bubblewrap user and
namespace setup. The package has no non-stdlib dependency for this feature.

This is a small primitive, not a general-purpose sandbox service. Keep the
worker fixed and narrow, do not add user-controlled code or command arguments,
and retain gateway authorization around its use. The probe demonstrates the
specific file and network restrictions at startup; it is not a proof against
kernel vulnerabilities or every possible host side channel.

## Dashboard WebAssembly worker

The monitor uses a separate fixed counter in `agentshield.wasm`. Each run
creates a fresh store with five million fuel units and one 64 KiB memory page.
There are no module imports or WASI handles. The endpoint accepts no user code
and always counts the synthetic public report. The counter counts Unicode
code points and splits words on bytes at or below ASCII space. Its execution
does not depend on the optional OS worker passing the platform probes.
