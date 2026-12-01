"""Canaries (arithmetic.md section 14) and the host-side recorder (E7)."""
import numpy as np
import pytest

from n3.front import make_front, port_units, run_front
from n3.head import head_logits, read_head
from n3.maintain import Canaries, canary_distance, canary_drift, drift_byte, record_canaries
from n3.recorder import Capture, contributions, node_alarms, peer_deviation, pinpoint, render_report
from n3.plugins.leaky_bank import LEAKY_BANK, LeakyBankParams
from tests.helpers import CANARY_STEPS, bank_demo, demo


def test_drift_is_the_mean_total_variation_distance_in_255ths():
    recorded = np.array([[255, 0], [128, 127]])
    assert drift_byte(recorded, recorded) == 0
    assert drift_byte(np.array([[0, 255], [128, 127]]), recorded) == 128      # one of two canaries fully flipped
    assert drift_byte(np.array([[0, 255], [0, 255]]), np.array([[255, 0], [255, 0]])) == 255


def test_canaries_are_silent_on_the_front_that_recorded_them_and_speak_on_another():
    parts, _, _, experience = demo()
    canaries = record_canaries(parts.shadow, parts.head, experience[:5])
    assert canaries.recorded.shape == (5, 4) and canary_drift(parts.shadow, parts.head, canaries) == 0
    assert canary_drift(parts.front, parts.head, canaries) > 0



def test_a_canary_of_a_stateful_front_runs_its_inputs_in_order_from_a_fresh_state_of_its_own():
    parts, _ = bank_demo()
    canaries, steps = parts.canaries, CANARY_STEPS
    assert canaries.steps == steps and canaries.recorded.shape == (3, 2) and len(canaries.inputs) == 3 * steps
    for k in range(3):
        units = run_front(parts.front, canaries.inputs[k * steps:(k + 1) * steps])
        last = port_units(parts.front, tuple(u[-1:] for u in units), parts.head.port)
        assert np.array_equal(read_head(parts.head, head_logits(parts.head, last))[2][0], canaries.recorded[k])
    assert canaries.recorded[0].argmax() == 0 and canaries.recorded[1].argmax() == 1          # a rise, then a fall
    assert canary_drift(parts.front, parts.head, canaries) == 0
    numb = make_front(LEAKY_BANK, LeakyBankParams((0, 0, 0), (3,)))                          # its means never lag
    whole = canary_distance(numb, parts.head, canaries, 0, 3)
    assert whole > 0 and whole == sum(canary_distance(numb, parts.head, canaries, k, 1) for k in range(3))


def test_canaries_hold_their_steps_for_every_canary():
    with pytest.raises(ValueError, match="steps"):
        Canaries(np.zeros((5, 1, 1), np.uint8), np.zeros((2, 2), np.uint8), steps=2)
    with pytest.raises(ValueError, match="steps"):
        Canaries(np.zeros((514, 1, 1), np.uint8), np.zeros((2, 2), np.uint8), steps=257)       # beyond a byte's L
    parts, _, _, experience = demo()
    with pytest.raises(ValueError, match="state"):                                           # bundle.md, 12
        record_canaries(parts.shadow, parts.head, experience[:4], steps=2)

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
