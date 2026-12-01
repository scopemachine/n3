"""A device (spec/arithmetic.md, section 16c): the hardware that runs n³, with one radio and one clock. It hosts
nodes and resolvers, each with its own sender id, on one tick of its Rhythm Machine; delivers between them locally
(a resolver hears its device's nodes the same tick, everything else the next); and sends one heartbeat for all.

A tick runs in two phases, `sense` and `finish` (`step` runs both): the nodes' ports messages are known after
`sense`, so a simulation can deliver them to other devices in the same tick, as NodeRuntime's phases allow. Its
`night` scores its nodes, mutes a dead sensor's in its resolvers and refits its natural readers (section 16g)."""
from dataclasses import dataclass

from n3.health import Health
from n3.message import SENDER_RESOLVER
from n3.rhythm import RhythmMachine


@dataclass(frozen=True)
class DeviceTick:
    """What one tick of a device did."""
    frames: tuple           # the transmissions, in order: nodes' messages, decisions, the heartbeat
    nodes: dict             # sender id -> the node's Report
    resolvers: dict         # sender id -> the resolver's ResolverReport
    heartbeat: bytes        # b"" when none was due


class Device:
    def __init__(self, device_id, nodes=(), resolvers=(), health=None):
        """nodes: NodeRuntime instances; resolvers: Resolver instances; health: HealthSettings, or None for none."""
        ids = [c.parts.policy.sender_id for c in (*nodes, *resolvers)]
        if len(set(ids)) != len(ids) or device_id in ids:
            raise ValueError("every sender on a device, and the device, has its own sender id")
        self.nodes = {n.parts.policy.sender_id: n for n in sorted(nodes, key=lambda n: n.parts.policy.sender_id)}
        self.resolvers = {r.parts.policy.sender_id: r for r in sorted(resolvers, key=lambda r: r.parts.policy.sender_id)}
        hosted = {**{s: n.parts.policy.node_type for s, n in self.nodes.items()}, **dict.fromkeys(self.resolvers, SENDER_RESOLVER)}
        rhythms = sorted([(n.parts.policy.heartbeat_ticks, s, n.parts.policy.period_tenths) for s, n in self.nodes.items()]
                         + [(r.parts.policy.heartbeat_ticks, s, r.parts.policy.period_tenths) for s, r in self.resolvers.items()])
        if not rhythms:
            raise ValueError("a device hosts at least one node or resolver")
        heartbeat_ticks, _, period = rhythms[0]                 # the quickest rhythm it hosts
        self.rhythm = RhythmMachine(device_id, heartbeat_ticks, period, hosted)
        self._local, self._ports = [], None                     # (sender, bytes) sent the tick before; this tick's ports
        self.health = None if health is None else self._health(health)

    def _health(self, settings):
        if set(settings.inputs) != set(self.nodes):
            raise ValueError(f"health names an input for each node: {sorted(self.nodes)}")
        return Health([(s, settings.inputs[s], n.units) for s, n in self.nodes.items()], settings.day_ticks,
                      settings.commissioning_nights)

    @property
    def device_id(self):
        return self.rhythm.device_id

    def sense(self, inputs):
        """inputs: node sender id -> its sensor frame. Starts the tick; returns the nodes' ports messages."""
        if set(inputs) != set(self.nodes):
            raise ValueError(f"one input per node: {sorted(self.nodes)}")
        for s, node in self.nodes.items():
            node.check_frame(inputs[s])                         # refused before anything changes
        self.rhythm.tick()
        self._ports = {s: node.sense(inputs[s]) for s, node in self.nodes.items()}
        if self.health is not None:
            self.health.observe({s: node.code for s, node in self.nodes.items()})
        return [p for p in self._ports.values() if p]

    def finish(self, heard=()):
        """The rest of the tick, on the radio messages (bytes) that arrived: listening, the resolvers, the heartbeat."""
        if self._ports is None:
            raise RuntimeError("no tick in progress: call sense first")
        heard, before = list(heard), self._local
        nodes = {}
        for s, node in self.nodes.items():
            node.listen(heard + [data for sender, data in before if sender != s])
            nodes[s] = node.finish()
        sent_now = [(s, p) for s, p in self._ports.items() if p]
        resolvers = {}
        for s, resolver in self.resolvers.items():                # local: this tick's node messages; older decisions
            local = [data for sender, data in sent_now] + [data for sender, data in before   # and the heartbeat
                                                          if sender in (*self.resolvers, self.device_id) and sender != s]
            resolvers[s] = resolver.step(heard + local)
        sent_now += [(s, r.out) for s, r in resolvers.items() if r.out]
        for s, _ in sent_now:
            self.rhythm.transmitted(s)
        heartbeat = b""
        if self.rhythm.end_tick():
            heartbeat = self.rhythm.heartbeat({**{s: r.card for s, r in nodes.items()},
                                               **{s: r.card for s, r in resolvers.items()}})
        self._local, self._ports = sent_now + ([(self.device_id, heartbeat)] if heartbeat else []), None
        return DeviceTick(tuple(data for _, data in sent_now) + ((heartbeat,) if heartbeat else ()), nodes, resolvers,
                          heartbeat)

    def step(self, inputs, heard=()):
        self.sense(inputs)
        return self.finish(heard)

    def night(self):
        """Health's night, its mutes and unmutes in every resolver that hears those senders, then each natural reader's
        refit (section 16g). Returns health's report, or None without health."""
        report = None if self.health is None else self.health.night()
        for resolver in self.resolvers.values():
            if report is not None:
                for s in (s for s in report.muted if resolver.hears(s)):
                    resolver.mute(s)
                for s in (s for s in report.unmuted if resolver.hears(s)):
                    resolver.unmute(s)
            if resolver.learns_naturally:
                resolver.night()
        return report

    def publish_calibration(self, node_id):
        """A node's calibration update (protocol.md, section 7): its fragments, which count as the node speaking."""
        if node_id not in self.nodes:
            raise ValueError(f"node {node_id} is not on device {self.device_id}")
        fragments = self.nodes[node_id].publish_calibration()
        self.rhythm.transmitted(node_id)
        return fragments
