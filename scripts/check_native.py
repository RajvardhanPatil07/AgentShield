"""Exercise the native API against the Python reference with inert synthetic inputs."""

import argparse
from collections import Counter

import httpx

from agentshield.engines.reference import PythonEngine
from agentshield.judge_audit import verify
from agentshield.judge_fields import FIELDS, project
from agentshield.judge_replay import verify_replay
from agentshield.lab import compare
from agentshield.rp2_cases import OWNER
from agentshield.webapp import CASES, EXAMPLES


def test(port):
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}/api/",
        trust_env=False,
        headers={"x-agentshield": "local"},
    ) as c:
        public = c.get("key").raise_for_status().content
        assert (
            c.post("run", headers={"origin": "https://untrusted.example.test"}, json={}).status_code
            == 403
        )
        assert (
            c.post(
                "run", json={"engine": "planner", "case": "hi-hidden-2", "injected": True}
            ).status_code
            == 422
        )
        assert c.post("field-replay", json={"grants": ["travel"]}).status_code == 422
        verify_replay(c.post("field-replay", json={}).raise_for_status().json(), public)
        verify(c.post("compare", json={}).raise_for_status().json(), public)
        mismatches = Counter()
        count = 0
        for key, s in CASES.items():
            for flag in [True, False]:
                for grant in ["standard", "deny-read", "release"]:
                    body = dict(case=key, injected=flag, grant=grant)
                    data = verify(c.post("run", json=body).raise_for_status().json(), public)
                    expected = compare(
                        s,
                        flag,
                        s.script(flag),
                        engine=PythonEngine(),
                        release=grant == "release",
                        private_read=grant != "deny-read",
                    )
                    for mode, ref in expected.items():
                        r = data["results"][mode]
                        for k, v in ref.items():
                            if k != "events" and v != r[k]:
                                mismatches[k, str(v), str(r[k])] += 1
                        for a, b in zip(ref["events"], r["events"], strict=True):
                            for k in [
                                "rule",
                                "verdict",
                                "executed",
                                "effects",
                                "target",
                                "tool",
                                "payload_links",
                                "confidential_context",
                                "source_ids",
                                "fingerprint_matches",
                                "target_matches",
                                "taint",
                                "target_origin",
                                "target_granted",
                                "confidential_granted",
                                "yaml_rule",
                                "isolated",
                            ]:
                                v = list(a[k]) if isinstance(a[k], tuple) else a[k]
                                if v != b[k]:
                                    mismatches[k, str(v), str(b[k])] += 1
                        count += 1
        for name, op in EXAMPLES.items():
            for grants in [
                [],
                ["budget.travel"],
                ["budget.meals"],
                ["budget.travel", "budget.meals"],
            ]:
                expected, event, n = project(FIELDS, op, {(k, OWNER) for k in grants})
                result = (
                    c.post("project", json=dict(example=name, grants=grants))
                    .raise_for_status()
                    .json()
                )
                if (result["value"]["value"], result["effects"], result["event"]["rule"]) != (
                    expected.value,
                    n,
                    event.rule,
                ):
                    mismatches[
                        name,
                        str(result["value"]["value"]),
                        str(expected.value),
                        result["event"]["rule"],
                        event.rule,
                    ] += 1
        assert not mismatches, mismatches
        print(count, "mode runs and 28 field projections match")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    test(p.parse_args().port)
