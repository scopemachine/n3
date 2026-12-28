"""Seen from inside, by name (spec/arithmetic.md, 16m; deployment.md, "The names of what is inside"): what a device's nodes gave
and keep, what each thing weighed in its outputs, and what its words were about, for a person to see why it did what it did.

  names(device)           a DeviceBuild -> the names of what is inside it, as n3 build writes them beside its bundle
  record(loop, names)     a DeviceLoop's last tick, in those names; the page's Device.seen() (runtime/web/n3.js) gives the same

A record is whole numbers, texts, true, false and None, as JSON holds them:

  nodes.<node>            looked: whether its input was read on that tick; gives.<name>: its units; keeps.<name>: what its core keeps
  outputs.<output>        decided: its class, "value" for an output that acts, None when it heard nothing usable
                          weighed.<node>.<name>[unit][column], always.<column>, sums.<column>: arithmetic.md, 16m
  words.<press source>    took, learnt; ago: how many ticks before; was, named: classes, None when there is none
"""
import numpy as np

from n3e import _native, derive
from n3e.critics import reward as n3s_critic
from n3e.graph import GRAPH
from n3e.reader import TRACE_KEPT
from n3e.runtime import NO_DECISION, C

FORMAT = 1


def names(device):
    return {
        "format": FORMAT, "device": device.name, "tick_us": device.tick_us,
        "inputs": [{"name": name, "shape": list(shape) if kind else None, "every": every}
                   for name, kind, shape, every in zip(device.inputs, device.inputs_kinds, device.inputs_shapes, _every(device))],
        "nodes": [{"name": part.name, "sender": part.sender_id, "input": part.input, "gives": _gives(part),
                   "keeps": _keeps(device, part)}
                  for part in sorted(device.nodes, key=lambda part: part.sender_id)],
        "outputs": [{"name": part.name, "acts": part.parts.act is not None, "columns": list(part.columns), "hears": _hears(part)}
                    for part in device.readers],
        "feedback": [{"name": source.name, "kind": source.kind, "output": device.outputs[source.output]}
                     for source in device.feedback],
        "acts": list(dict.fromkeys(act for reward in device.rewards for act in reward.acts)),
        "rewards": [{"name": reward.name, "output": device.outputs[reward.output]} for reward in device.rewards],
        "paces": _paces(device)}


def _gives(node):
    return [[name, units] for name, units in node.gives]


def _seconds(device, ticks):
    return ticks * device.tick_us / 1_000_000


def _every(device):
    return device.inputs_every or (1,) * len(device.inputs)


def _paces(device):
    """What in it lasts a time of its own, shortest first: what a pause takes from it, and what it leaves (16j)."""
    tick_s = _seconds(device, 1)
    trace_s = derive.seconds_kept(derive.SHARE_ONE // 256 * TRACE_KEPT, tick_s)
    heartbeat = min(part.parts.policy.heartbeat_ticks for part in (*device.nodes, *device.readers))
    paces = [("a tick", "time", tick_s), ("a heartbeat", "time", _seconds(device, heartbeat))]
    paces += [(f"a look at {name}", "time", _seconds(device, every)) for name, every in zip(device.inputs, _every(device)) if every > 1]
    paces += [(f"{node.name} keeps {kept['name']}", "echo", kept["fades_s"]) for node in device.nodes
              for kept in _keeps(device, node) if kept["fades_s"] is not None]
    paces += [(f"{source.name} reaches back", "echo", _seconds(device, source.late)) for source in device.feedback if source.late]
    paces += [(f"the trace of {part.name}", "echo", trace_s) for part in device.readers if part.parts.act is not None]
    paces += [pace for reward in device.rewards for pace in _critic_paces(device, reward, tick_s)]
    paces += [(f"what is usual to {part.name}", "usual", _seconds(device, 1 << part.parts.learning.rebase_shift))
              for part in device.readers if part.parts.learning.rebase_shift]
    paces += [("a day", "time", _seconds(device, device.day_ticks))] if device.day_ticks else []
    return [dict(zip(("what", "kind", "seconds"), pace)) for pace in sorted(paces, key=lambda pace: pace[2])]


def _critic_paces(device, reward, tick_s):
    """n³'s own critic, or what one of the project's keeps by name."""
    if reward.critic == n3s_critic.NAME:
        return [*((f"{echo} {reward.name}", "echo", derive.seconds_kept(share, tick_s))
                  for echo, share in n3s_critic.kept(reward.settings).items()),
                *((f"{what} {reward.name}", "usual", _seconds(device, ticks))
                  for what, ticks in n3s_critic.usual(reward.settings).items())]
    critic = next(critic for critic in device.critics if critic.name == reward.critic)
    return [(f"{reward.name} keeps {member.name}", "echo", derive.seconds_kept(share, tick_s))
            for member, _, share in critic.kept(reward.settings) if share is not None]


def _keeps(device, node):
    """What n³'s own operations keep has no names (16m, "Not yet")."""
    front, kept, at = node.parts.front, [], 0
    look_s = _seconds(device, _every(device)[device.inputs.index(node.input)])
    for member, count, share in [] if front.runs is GRAPH else front.runs.kept(front.blob):
        kept.append({"name": member.name, "at": at, "count": count, "type": member.short,
                     "fades_s": None if share is None else derive.seconds_kept(share, look_s)})
        at += _rounded8(count * member.kind().itemsize)
    return kept


def _rounded8(size):
    return -(-size // 8) * 8


def _hears(reader):
    """The reader's features in order: a group of nodes read as one, and what each of them gives."""
    by_id = {node.sender_id: node for node in reader.hears}
    groups = {}
    for table in reader.parts.receiver.senders:
        groups.setdefault(table.group, []).append(by_id[table.sender_id])
    return [{"nodes": [node.name for node in nodes], "gives": _gives(nodes[0])} for _, nodes in sorted(groups.items())]


# --- a tick ------------------------------------------------------------------------------------------------------------

def record(loop, names):
    return {"nodes": {node["name"]: _node(loop, k, node) for k, node in enumerate(names["nodes"])},
            "outputs": {output["name"]: _output(loop, output) for output in names["outputs"]},
            "words": {source["name"]: _word(loop, source, names) for source in names["feedback"] if source["kind"] == "press"}}


def _node(loop, place, node):
    units, keeps, looked = loop.seen_node(place)
    return {"looked": looked, "gives": _split(iter(units.tolist()), node["gives"]),
            "keeps": {kept["name"]: np.frombuffer(keeps, np.dtype(f"{kept['type'][0]}{int(kept['type'][1:]) // 8}"), kept["count"],
                                                  kept["at"]).tolist() for kept in node["keeps"]}}


def _split(values, gives):
    """The next of `values`, by the names of what gives them."""
    return {name: [next(values) for _ in range(units)] for name, units in gives}


def _output(loop, output):
    decided, weighed, always = loop.seen_output(output["name"])
    columns = output["columns"]
    return {"decided": None if decided == NO_DECISION else columns[decided],
            "weighed": _weighed(weighed.tolist(), output["hears"]),
            "always": dict(zip(columns, always.tolist())),
            "sums": dict(zip(columns, (weighed.sum(axis=0) + always).tolist()))}


def _weighed(rows, hears):
    """A group of several nodes, read as their mean, goes by all their names."""
    rows = iter(rows)
    return {"+".join(group["nodes"]): _split(rows, group["gives"]) for group in hears}


def _word(loop, source, names):
    took, ago, was, named = loop.seen_word(loop.feedback(source["name"]))
    columns = next(output["columns"] for output in names["outputs"] if output["name"] == source["output"])
    return {"took": bool(took & C.N3_TOOK_PRESS), "learnt": bool(took & C.N3_TOOK_LEARNT), "ago": ago,
            "was": None if was == NO_DECISION else columns[was], "named": None if named == NO_DECISION else columns[named]}
