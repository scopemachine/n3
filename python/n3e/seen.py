"""Seen from inside, by name (spec/arithmetic.md, 16m; deployment.md, "The names of what is inside"): what a device's views gave
and keep, what each thing weighed in its outputs, and what its words were about, for a person to see why it did what it did.

  names(device)           a DeviceBuild -> the names of what is inside it, as n3 build writes them beside its bundle
  record(loop, names)     a DeviceLoop's last tick, in those names; the page's Device.seen() (runtime/web/n3.js) gives the same
  why(weighing)           of an output in a record: what weighed most in its decision, against the class it nearly was
  changed(word)           of a word in a record: what it changed in how its moment is decided, on a loop told to watch()
  taught(reward)          of a reward in a record: what the last moment judged taught of the class chosen there, on such a loop

A record is whole numbers, texts, true, false and None, as JSON holds them:

  views.<view>            looked: whether its input was read on that tick; gives.<name>: its units; keeps.<name>: what its core keeps
  outputs.<output>        columns: its classes in order, "value" alone for an output that acts
                          decided: one of them, None when it heard nothing usable
                          weighed.<view>.<name>[unit][column], always.<column>, sums.<column>: arithmetic.md, 16m
                          said: of one that decides and has a reward, the same three of what people said alone, a part of the above
  words.<press source>    took, learnt; ago: how many ticks before; was, named: classes, None when there is none; of a source
                          watched, before and after: its moment as an output, None when it took no press about one
  rewards.<reward>        of an output that decides: judged, how many moments were on that tick; of the last, ago: how many ticks before;
                          felt; chosen: its class; worth: what that class was thought to be worth there before and after, 65,536 a
                          unit of reward; and, watched, before and after as a word's
"""
import numpy as np

from n3e import _native, derive
from n3e.critics import outcome
from n3e.critics import reward as n3s_critic
from n3e.graph import GRAPH
from n3e.reader import TRACE_KEPT
from n3e.runtime import NO_DECISION, C

FORMAT = 1
SURE = 1 << 22                          # the lead a lesson aims to give the class it names (16e)


def names(device):
    return {
        "format": FORMAT, "device": device.name, "tick_us": device.tick_us,
        "inputs": [{"name": name, "shape": list(shape) if kind else None, "every": every}
                   for name, kind, shape, every in zip(device.inputs, device.inputs_kinds, device.inputs_shapes, _every(device))],
        "views": [{"name": part.name, "sender": part.sender_id, "input": part.input, "gives": _gives(part),
                   "keeps": _keeps(device, part)}
                  for part in sorted(device.views, key=lambda part: part.sender_id)],
        "outputs": [{"name": part.name, "acts": part.parts.act is not None, "columns": list(part.columns), "hears": _hears(part)}
                    for part in device.readers],
        "feedback": [{"name": source.name, "kind": source.kind, "output": device.outputs[source.output]}
                     for source in device.feedback],
        "acts": list(dict.fromkeys(act for reward in device.rewards for act in reward.acts)),
        "rewards": [{"name": reward.name, "output": device.outputs[reward.output]} for reward in device.rewards],
        "paces": _paces(device)}


def _gives(view):
    return [[name, units] for name, units in view.gives]


def _seconds(device, ticks):
    return ticks * device.tick_us / 1_000_000


def _every(device):
    return device.inputs_every or (1,) * len(device.inputs)


def _paces(device):
    """What in it lasts a time of its own, shortest first: what a pause takes from it, and what it leaves (16j)."""
    tick_s = _seconds(device, 1)
    trace_s = derive.seconds_kept(derive.SHARE_ONE // 256 * TRACE_KEPT, tick_s)
    heartbeat = min(part.parts.policy.heartbeat_ticks for part in (*device.views, *device.readers))
    paces = [("a tick", "time", tick_s), ("a heartbeat", "time", _seconds(device, heartbeat))]
    paces += [(f"a look at {name}", "time", _seconds(device, every)) for name, every in zip(device.inputs, _every(device)) if every > 1]
    paces += [(f"{view.name} keeps {kept['name']}", "echo", kept["fades_s"]) for view in device.views
              for kept in _keeps(device, view) if kept["fades_s"] is not None]
    paces += [(f"{source.name} reaches back", "echo", _seconds(device, source.late)) for source in device.feedback if source.late]
    paces += [(f"the trace of {part.name}", "echo", trace_s) for part in device.readers if part.parts.act is not None]
    paces += [pace for reward in device.rewards for pace in _critic_paces(device, reward, tick_s)]
    paces += [(f"what is usual to {part.name}", "usual", _seconds(device, 1 << part.parts.learning.rebase_shift))
              for part in device.readers if part.parts.learning.rebase_shift]
    paces += [("a day", "time", _seconds(device, device.day_ticks))] if device.day_ticks else []
    return [dict(zip(("what", "kind", "seconds"), pace)) for pace in sorted(paces, key=lambda pace: pace[2])]


def _critic_paces(device, reward, tick_s):
    """How long an output that decides waits; what n³'s own critic, or one of the project's, keeps by name."""
    if reward.critic == outcome.NAME:
        return [(f"{reward.name} waits for what follows", "time", outcome.Settings.read(reward.settings).window * tick_s)]
    if reward.critic == n3s_critic.NAME:
        return [*((f"{echo} {reward.name}", "echo", derive.seconds_kept(share, tick_s))
                  for echo, share in n3s_critic.kept(reward.settings).items()),
                *((f"{what} {reward.name}", "usual", _seconds(device, ticks))
                  for what, ticks in n3s_critic.usual(reward.settings).items())]
    critic = next(critic for critic in device.critics if critic.name == reward.critic)
    return [(f"{reward.name} keeps {member.name}", "echo", derive.seconds_kept(share, tick_s))
            for member, _, share in critic.kept(reward.settings) if share is not None]


def _keeps(device, view):
    """What n³'s own operations keep has no names (16m, "Not yet")."""
    front, kept, at = view.parts.front, [], 0
    look_s = _seconds(device, _every(device)[device.inputs.index(view.input)])
    for member, count, share in [] if front.runs is GRAPH else front.runs.kept(front.blob):
        kept.append({"name": member.name, "at": at, "count": count, "type": member.short,
                     "fades_s": None if share is None else derive.seconds_kept(share, look_s)})
        at += _rounded8(count * member.kind().itemsize)
    return kept


def _rounded8(size):
    return -(-size // 8) * 8


def _hears(reader):
    """The reader's features in order: a group of views read as one, and what each of them gives."""
    by_id = {view.sender_id: view for view in reader.hears}
    groups = {}
    for table in reader.parts.receiver.senders:
        groups.setdefault(table.group, []).append(by_id[table.sender_id])
    return [{"views": [view.name for view in views], "gives": _gives(views[0])} for _, views in sorted(groups.items())]


# --- a tick ------------------------------------------------------------------------------------------------------------

def record(loop, names):
    return {"views": {view["name"]: _view(loop, k, view) for k, view in enumerate(names["views"])},
            "outputs": {output["name"]: _output(loop, output) for output in names["outputs"]},
            "words": {source["name"]: _word(loop, source, names) for source in names["feedback"] if source["kind"] == "press"},
            "rewards": {reward["name"]: _reward(loop, reward, names) for reward in names["rewards"]
                        if not _output_named(names, reward["output"])["acts"]}}


def _output_named(names, name):
    return next(output for output in names["outputs"] if output["name"] == name)


def _view(loop, place, view):
    units, keeps, looked = loop.seen_view(place)
    return {"looked": looked, "gives": _split(iter(units.tolist()), view["gives"]),
            "keeps": {kept["name"]: np.frombuffer(keeps, np.dtype(f"{kept['type'][0]}{int(kept['type'][1:]) // 8}"), kept["count"],
                                                  kept["at"]).tolist() for kept in view["keeps"]}}


def _split(values, gives):
    """The next of `values`, by the names of what gives them."""
    return {name: [next(values) for _ in range(units)] for name, units in gives}


def _output(loop, output):
    decided, *weighed = loop.seen_output(output["name"])
    said = loop.seen_output_said(output["name"])
    return _weighing(output, decided, *weighed) | ({} if said is None else {"said": _weighings(output, *said)})


def _weighing(output, decided, weighed, always):
    columns = output["columns"]
    return {"columns": columns, "decided": None if decided == NO_DECISION else columns[decided]} | _weighings(output, weighed, always)


def _weighings(output, weighed, always):
    columns = output["columns"]
    return {"weighed": _weighed(weighed.tolist(), output["hears"]),
            "always": dict(zip(columns, always.tolist())),
            "sums": dict(zip(columns, (weighed.sum(axis=0) + always).tolist()))}


def _weighed(rows, hears):
    """A group of several views, read as their mean, goes by all their names."""
    rows = iter(rows)
    return {"+".join(group["views"]): _split(rows, group["gives"]) for group in hears}


def _word(loop, source, names):
    place = loop.feedback(source["name"])
    took, ago, was, named = loop.seen_word(place)
    output = _output_named(names, source["output"])
    columns, change = output["columns"], loop.seen_change(place)
    word = {"took": bool(took & C.N3_TOOK_PRESS), "learnt": bool(took & C.N3_TOOK_LEARNT), "ago": ago,
            "was": None if was == NO_DECISION else columns[was], "named": None if named == NO_DECISION else columns[named]}
    if change is not None:
        word |= _change(output, change, was != NO_DECISION)
    return word


def _change(output, change, happened):
    """A moment watched, as an output, before what changed it and after."""
    return {when: _weighing(output, int(np.argmax(weighed.sum(axis=0) + always)), weighed, always) if happened else None
            for when, (weighed, always) in zip(("before", "after"), change)}


def _reward(loop, reward, names):
    place = loop.reward_index(reward["name"])
    judged, ago, felt, chosen, *worth = loop.seen_reward(place)
    output, change = _output_named(names, reward["output"]), loop.seen_taught(place)
    told = {"judged": judged, "ago": ago, "felt": felt, "chosen": None if chosen == NO_DECISION else output["columns"][chosen],
            "worth": worth}
    return told if change is None else told | _change(output, change, judged > 0)


# --- three readings of it (16m) ------------------------------------------------------------------------------------------

def why(weighing):
    """None for an output that decided nothing. `over`: the class it nearly was, None for an output that acts; `by`: how far ahead
    of it; `always`: how much of that is there on any moment. `parts`, the one that weighed most first: `by`, for what was
    decided when above 0, unit by unit in `units`; `without`: what it would have been had that read as it usually does.
    Where a reward says what its classes are worth, `said`: how much of `by` people said, the rest being what it felt; `said_always`,
    of `always`; and in each part, of its own."""
    decided, sums, said = weighing["decided"], weighing["sums"], weighing.get("said")
    if decided is None:
        return None
    over = _first_largest([column for column in weighing["columns"] if column != decided], sums)
    parts = []
    for view, name, rows in _named_rows(weighing):
        units = _towards(decided, over, rows)
        left = {column: total - sum(row[column] for row in rows) for column, total in sums.items()}
        parts.append({"view": view, "name": name, "by": sum(units), "units": units,
                      "without": left[decided] if over is None else _first_largest(weighing["columns"], left)})
    told = {"decided": decided, "over": over, "by": _lead(decided, over, sums), "always": _lead(decided, over, weighing["always"])}
    if said is not None:
        told |= {"said": _lead(decided, over, said["sums"]), "said_always": _lead(decided, over, said["always"])}
        for part, (_, _, rows) in zip(parts, _named_rows({"columns": weighing["columns"], **said})):
            part["said"] = sum(_towards(decided, over, rows))
    return told | {"parts": sorted(parts, key=_most(lambda part: part["by"]))}


def taught(reward):
    """None when no moment was judged. `by`: how much more its class `chosen` is worth at that moment than it was thought to be, less
    when below 0; `always` and each of `parts`, the one that moved most first, how much of that they took."""
    if not reward["judged"]:
        return None
    if "before" not in reward:
        raise ValueError("what a reward taught is kept by a loop told to watch() before it")
    chosen, before, after = (reward[key] for key in ("chosen", "before", "after"))
    parts = [{"view": view, "name": name, "by": sum(row[chosen] for row in rows_after) - sum(row[chosen] for row in rows)}
             for (view, name, rows), (_, _, rows_after) in zip(_named_rows(before), _named_rows(after))]
    return {"chosen": chosen, "felt": reward["felt"], "by": after["sums"][chosen] - before["sums"][chosen],
            "always": after["always"][chosen] - before["always"][chosen], "parts": sorted(parts, key=_most(lambda part: part["by"]))}


def changed(word):
    """None for a word about no moment. How far the class `named` is ahead of `over`, the one it was, at the word's moment: `before`
    the word and `after`; `always` and each of `parts`, the one that moved most first, the same way."""
    if "before" not in word:
        raise ValueError("what a word changed is kept by a loop told to watch() before the word")
    before, after, named, over = (word[key] for key in ("before", "after", "named", "was"))
    if before is None:
        return None
    if over == named:                                                    # it found the decision right
        over = why(before)["over"]
    parts = []
    for (view, name, rows), (_, _, rows_after) in zip(_named_rows(before), _named_rows(after)):
        units = [_towards(named, over, rows), _towards(named, over, rows_after)]
        parts.append({"view": view, "name": name, "before": sum(units[0]), "after": sum(units[1]), "units": units})
    return {"named": named, "over": over, "before": _lead(named, over, before["sums"]), "after": _lead(named, over, after["sums"]),
            "always": [_lead(named, over, when["always"]) for when in (before, after)],
            "parts": sorted(parts, key=_most(lambda part: part["after"] - part["before"]))}


def _named_rows(weighing):
    """(view, name, its units as {column: what it weighed}) of all it hears, in order."""
    return [(view, name, [dict(zip(weighing["columns"], row)) for row in units])
            for view, gives in weighing["weighed"].items() for name, units in gives.items()]


def _most(size):
    """The largest first, for or against; those alike by their names."""
    return lambda part: (-abs(size(part)), part["view"], part["name"])


def _lead(column, over, values):
    return values[column] - (0 if over is None else values[over])


def _towards(column, over, rows):
    return [_lead(column, over, row) for row in rows]


def _first_largest(columns, values):
    """The first column of the largest value, as a reader decides; None of none."""
    return max(columns, key=values.get, default=None)
