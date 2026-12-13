"""
Surgical Delta Runner for gosom/google-maps-scraper (MIT License).
Run locally (residential IP / 4G Android proxy) or with sticky residential proxy.
"""
import json
import subprocess
from pathlib import Path


def run_gosom_geogrid(
    query: str,
    bbox: str,
    output_json: str = "/tmp/voryx_maps_delta.json",
    proxy_url: str | None = None,
    concurrency: int = 2,
) -> list[dict]:
    """Invoke gosom/google-maps-scraper CLI in JSON mode with Geo-Grid."""
    cmd = [
        "google-maps-scraper",
        "-input", "-",
        "-results", output_json,
        "-json",
        "-c", str(concurrency),
        "-grid-bbox", bbox,
        "-email",
    ]
    if proxy_url:
        cmd.extend(["-proxies", proxy_url])

    proc = subprocess.run(cmd, input=f"{query}\n", text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"gosom scraper failed: {proc.stderr[:400]}")

    out_path = Path(output_json)
    if not out_path.exists():
        return []
    return [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines() if line.strip()]
