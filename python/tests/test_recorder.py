"""The host-side recorder (E7)."""
import numpy as np

from n3e.recorder import Capture, contributions, node_alarms, peer_deviation, pinpoint, render_report


def test_contributions_split_the_decision_margin_exactly_between_senders():
    rng = np.random.default_rng(0)
    n, d = 50, 3
    a, b, s = rng.normal(size=(n, d)), rng.normal(size=(n, d)), rng.normal(size=(n, d))
    parts = [np.hstack([a / 2, 0 * s]), np.hstack([b / 2, 0 * s]), np.hstack([0 * a, s])]
    mask = np.array([[1] * d + [0] * d, [1] * d + [0] * d, [0] * d + [1] * d])
    mu, sd = rng.normal(size=2 * d), rng.uniform(0.5, 2, 2 * d)
    w, bias = rng.normal(size=(2 * d, 4)), rng.normal(size=4)
    c, pred = contributions(parts, mask, mu, sd, w, bias)
    logits = ((sum(parts) - mu) / sd) @ w + bias
    margin = logits[np.arange(n), pred] - logits.mean(1) - (bias[pred] - bias.mean())
    np.testing.assert_allclose(c.sum(1), margin, rtol=1e-6, atol=1e-9)


def test_the_first_alarm_pinpoints_the_faulty_node_and_the_report_shows_it():
    rng = np.random.default_rng(0)
    z = np.repeat(rng.normal(size=(2000, 1, 5)), 4, axis=1) + 0.1 * rng.normal(size=(2000, 4, 5))
    z[1000:, 2] += 1.0
    dev = peer_deviation(z)
    alarms = node_alarms({f"n{i}": {"peer deviation": dev[:, i]} for i in range(4)}, calibrate=500, window=20, k_sd=3.0, hold=50)
    node, delay = pinpoint(alarms, after=1000)
    assert node == "n2" and 49 <= delay < 80 and pinpoint({"a": []}, 0) == (None, None)
    cap = Capture(nodes={"n2": "imagery"}, receiver="r", n_events=2000, influence={"n2": 0.5}, health={"n2": {"peer deviation": (1.0, 2.0)}},
                  anomalies=[(alarms["n2"][0][0], "n2", "peer deviation")], message_bytes=138, card_bytes=16)
    text = render_report(cap)
    assert "**n2** raised an alarm (peer deviation)" in text and "| n2 | peer deviation | 1 | 2 | 2.0× |" in text
