"""The recorder, host side (E7): what a network's own records tell about what it did.

  contributions   each sender's share of a receiver's decision, from logged messages and the receiver's own readout
  peer_deviation  how far each redundant node's message is from the mean of its peers'
  node_alarms     the alarm rule on every score a node reports; pinpoint: who raised the first alarm
  Capture, render_report   an observer's capture as a markdown report
These work on floats, for analysis; a device's own checks are in n3e.monitor and n3e.alarm.
"""
from dataclasses import dataclass, field

import numpy as np


def contributions(parts, mask, mu, sd, w, b):
    """parts: per sender (n, F) arrays summing to the receiver's features; mask: (senders, F), which features each
    sender feeds; logits = ((features − mu) / sd) @ w + b. Returns (contribution per event and sender, predicted
    class): the contributions add up to the chosen class's margin over the mean logit, less the bias part."""
    logits = ((sum(parts) - mu) / sd) @ w + b
    pred = logits.argmax(1)
    margin_weights = (w[:, pred] - w.mean(1, keepdims=True)).T
    share = mask / np.maximum(mask.sum(0), 1)
    return np.stack([((p - s * mu) / sd * margin_weights).sum(1) for p, s in zip(parts, share)], 1), pred


def peer_deviation(z):
    """z: (n, nodes, d) -> (n, nodes): mean squared distance of each node's message from its peers' mean."""
    peers = (z.sum(1, keepdims=True) - z) / (z.shape[1] - 1)
    return ((z - peers) ** 2).mean(2)


def running_trigger(errors, mu, sigma, window, k_sd, hold):
    """Events at which the alarm fires: the running mean over `window` errors has been above mu + k_sd × sigma
    for `hold` events in a row; it re-arms once it drops back."""
    cs = np.concatenate([[0.0], np.cumsum(errors)])
    i = np.arange(len(errors))
    lo = np.maximum(0, i - window + 1)
    above = (cs[i + 1] - cs[lo]) / (i + 1 - lo) > mu + k_sd * sigma
    fires, run, armed = [], 0, True
    for t, a in enumerate(above):
        run = run + 1 if a else 0
        armed = armed or not a
        if armed and run >= hold:
            fires.append(t)
            armed = False
    return fires


def node_alarms(scores, calibrate, window, k_sd, hold):
    """scores: node -> {score name -> series}. Returns node -> [(event, score name)] of every alarm after the
    calibration period (the first `calibrate` events give each score's usual level)."""
    out = {}
    for node, by_score in scores.items():
        alarms = []
        for name, e in by_score.items():
            e = np.asarray(e, float)
            run = np.array([e[max(0, i - window + 1):i + 1].mean() for i in range(calibrate)])
            alarms += [(i, name) for i in running_trigger(e, run.mean(), run.std(), window, k_sd, hold) if i >= calibrate]
        out[node] = sorted(alarms)
    return out


def pinpoint(alarms, after):
    """(the node with the earliest alarm at or after `after`, its delay), or (None, None)."""
    first = [(i, node) for node, a in alarms.items() for i, _ in a if i >= after]
    if not first:
        return None, None
    i, node = min(first)
    return node, i - after


@dataclass
class Capture:
    nodes: dict                      # name -> node type
    receiver: str
    n_events: int
    influence: dict                  # node -> mean contribution to the receiver's decisions
    health: dict                     # node -> {score -> (usual level, latest level)}
    journal: list = field(default_factory=list)      # (event, node, what happened)
    anomalies: list = field(default_factory=list)    # (event, node, the score that raised the alarm)
    message_bytes: int = 0
    card_bytes: int = 0


def render_report(cap):
    total = sum(abs(v) for v in cap.influence.values()) or 1.0
    lines = [f"# Flight Recorder report ({cap.n_events:,} events)", "", "## Topology", "",
             f"Receiver: **{cap.receiver}**. Senders (v0 messages of {cap.message_bytes} bytes; node cards of "
             f"{cap.card_bytes} bytes with each heartbeat):", ""]
    lines += [f"- {name} ({kind}) → {cap.receiver}" for name, kind in cap.nodes.items()]
    lines += ["", "## Influence (share of the receiver's decision margin)", "", "| node | influence | share |", "| --- | --- | --- |"]
    lines += [f"| {n} | {v:.3f} | {abs(v) / total:.0%} |" for n, v in sorted(cap.influence.items(), key=lambda t: -abs(t[1]))]
    lines += ["", "## Health (usual level → latest level)", "", "| node | score | usual | latest | ratio |", "| --- | --- | --- | --- | --- |"]
    for n, scores in cap.health.items():
        for s, (usual, latest) in scores.items():
            lines.append(f"| {n} | {s} | {usual:.3g} | {latest:.3g} | {latest / usual if usual else float('nan'):.1f}× |")
    lines += ["", "## Adaptation journal", ""] + ([f"- event {e}: {n}: {what}" for e, n, what in cap.journal] or ["- none"])
    lines += ["", "## Anomalies", ""] + ([f"- event {e}: **{n}** raised an alarm ({s})" for e, n, s in cap.anomalies] or ["- none"])
    return "\n".join(lines) + "\n"
