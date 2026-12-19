import socket
import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parents[2] / "scripts" / "demo.py"


def test_the_demo_runs_and_shows_masking_and_fallback():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    result = subprocess.run(
        [sys.executable, str(DEMO), "--once", "--port", str(port)],
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    seen_by_providers = [line for line in result.stdout.splitlines() if " saw:" in line]
    assert "primary saw:    Refund <EMAIL_1>, phone <MOBILE_1>, card <CARD_1>  [200]" in (
        line.strip() for line in seen_by_providers
    )
    assert not any("asha@example.com" in line for line in seen_by_providers)
    assert "app got back:   Fake reply to: Refund asha@example.com, phone" in result.stdout
    assert "'provider': 'backup', 'model': 'gpt-4o-mini', 'fallback_count': 1" in result.stdout
    assert "HTTP 502" in result.stdout
