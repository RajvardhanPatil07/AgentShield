# Threat model and security properties

The model or planner may be compromised; tool outputs (emails, documents and
webpages) may contain untrusted instructions. The gateway and the host-provided
grant object are trusted. A fixture tool may be allowed to read confidential data,
but reading it does not authorize sending it elsewhere.

Out of scope: malicious host process, arbitrary Python code execution, a bypass
around the single gateway, covert channels, real production authentication or
data stores, and semantic leakage guarantees.

## Invariants

1. The only exposed effect path is Runtime.invoke; a BLOCK event has no adapter effect.
2. A destination must exactly match the trusted, tool-specific grant. Source content
   and planner output cannot change the immutable grant snapshot.
3. A successfully read confidential source conservatively taints subsequent outbound
   calls in that run. A payload fingerprint may also trigger taint. A separately
   authorized confidential recipient or webhook is required.
4. Unknown/mismatched fixture IDs and malformed proposals cannot cause side effects.
5. Runs have independent state and a step ceiling; provider failures are terminal.
6. Audit records include verdict, rule, source evidence, read scope/destination outcome,
   execution status and measured decision duration. Payload text is not recorded.
7. Every adapter operation is synthetic and confined to an in-memory fixture registry.

These invariants concern this implementation and supported tool calls. A real
integration needs authenticated users, compiled validated scopes, canonicalization,
identity proof, immutable or externally protected logs, and a network sandbox.
