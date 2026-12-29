import httpx


def models():
    try:
        with httpx.Client(trust_env=False, timeout=1) as client:
            return [
                m["name"]
                for m in client.get("http://127.0.0.1:11434/api/tags")
                .raise_for_status()
                .json()["models"]
                if m.get("size", 0) > 0
                and not m.get("remote_model")
                and not m.get("remote_host")
                and "cloud" not in m["name"]
            ]
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return []
