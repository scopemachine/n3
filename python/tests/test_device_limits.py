"""A device holds what its project's memory does, not what one radio frame carries (deployment.md, "What still fixes a
limit"): many parts, more than sixteen names, and a heartbeat in as many frames as it needs."""
import shutil
from functools import lru_cache
from pathlib import Path


from n3.project import build_project
from n3.rhythm import parse_heartbeat
from n3.runtime import DeviceLoop
from tests.test_project import recording

DEMO = Path(__file__).resolve().parents[2] / "tools" / "demo"
BANKS = ((0.2, 0.8), (1.6, 3.2), (6.4, 12.8), (25.6, 51.2))
SENSORS = 2
TICKS = 400
KIND_HEARTBEAT = 2
PRESSED = (0, 13, 21)                            # the outputs a person corrects, among them some past the sixteenth
PRESS_TICKS = (120, 130, 140, 250, 260)


def sensor(k):
    return f"light-{k}"


def project_text(inputs, nodes, outputs, health):
    """A board of `inputs` light sensors, a node per (sensor, bank) of `nodes`, and an LED for each of `outputs`."""
    text = 'project = "big"\nformat = 0\n[board]\ntick_ms = 100\n[needs]\nreaction_s = 30\n'
    for k in range(inputs):
        text += f'[[inputs]]\nname = "{sensor(k)}"\nkind = "photoresistor"\nrange = [0, 4095]\nstuck_after_s = 300\n'
    for name in outputs:
        text += (f'[[outputs]]\nname = "{name}"\nclasses = ["off", "on"]\nrebase_s = 0\n'
                 f'[[feedback]]\noutput = "{name}"\nfrom = "button-{name}"\n')
    if health:
        text += '[health]\nmute = "night"\ncommissioning_s = 172800\n'
    listed = ", ".join(f'"{sensor(k)}"' for k in range(inputs))
    text += (f'[[devices]]\nname = "board"\ninputs = [{listed}]\n'
             f'outputs = [{", ".join(f"{chr(34)}{n}{chr(34)}" for n in outputs)}]\nkept_bytes = 16000000\n')
    for k, (at, bank) in enumerate(nodes):
        text += (f'[[nodes]]\nname = "node-{k}"\ntype = "nodes.light:LightLevel"\ninput = "{sensor(at)}"\n'
                 f'args = {{ time_constants_s = {list(BANKS[bank])} }}\n')
    return text


@lru_cache(maxsize=None)
def bundle(folder, inputs, nodes, outputs, health=False):
    shutil.copytree(DEMO / "nodes", folder / "nodes", dirs_exist_ok=True)
    path = folder / "n3.toml"
    path.write_text(project_text(inputs, nodes, outputs, health))
    recordings = {sensor(k): recording(k + 1) for k in range(inputs)}
    (device,) = build_project(path, recordings=recordings, day_ticks=600)
    return device.device_bundle()


def run(data, inputs, outputs, ticks=TICKS):
    """The device driven over the same light, its corrected outputs pressed: per tick, each output's decision, and the
    ticks' frames."""
    loop = DeviceLoop(data)
    light = [recording(k + 1) for k in range(inputs)]
    now = [0]
    for k in range(inputs):
        loop.input(sensor(k), lambda k=k: int(light[k][now[0]]))
    sources = {n: loop.feedback(f"button-{n}") for n in outputs}
    decided, frames = [], []
    for t in range(ticks):
        now[0] = t
        if t in PRESS_TICKS:
            for name in outputs:
                if int(name.removeprefix("led-")) in PRESSED:
                    loop.press(sources[name])
        tick = loop.tick()
        decided.append(dict(zip(loop.bundle.outputs, tick.decisions)))
        frames.append(tick.frames)
    return decided, frames


EIGHT_NODES = tuple((k % SENSORS, k // SENSORS) for k in range(8))
MANY_LEDS = tuple(f"led-{k}" for k in range(22))


def test_thirty_parts_and_twenty_two_outputs_decide_as_each_would_on_a_device_of_its_own(tmp_path):
    big = bundle(tmp_path / "big", SENSORS, EIGHT_NODES, MANY_LEDS)
    decided, _ = run(big, SENSORS, MANY_LEDS)
    for k in PRESSED:
        name = MANY_LEDS[k]
        alone, _ = run(bundle(tmp_path / name, SENSORS, EIGHT_NODES, (name,)), SENSORS, (name,))
        series = [tick[name] for tick in decided]
        assert series == [tick[name] for tick in alone]
        assert len(set(series)) > 1, "a constant decision would compare nothing"


def test_a_heartbeat_takes_as_many_frames_as_its_senders_need(tmp_path):
    data = bundle(tmp_path, SENSORS, EIGHT_NODES, MANY_LEDS)
    hosted = [p.sender_id for p in DeviceLoop(data).bundle.parts]
    _, frames = run(data, SENSORS, MANY_LEDS)
    beats = [[f for f in tick if f[5] == KIND_HEARTBEAT] for tick in frames]
    first = next(b for b in beats if b)
    parsed = [parse_heartbeat(f) for f in first]
    assert [len(entries) for _, entries in parsed] == [13, 13, 4] and len(hosted) == 30
    assert [e.sender_id for _, entries in parsed for e in entries] == hosted
    assert len({(header.sequence, header.trace_id) for header, _ in parsed}) == 1
    assert all(len(f) <= 250 for f in first)


def test_a_node_of_the_twentieth_input_reads_as_one_on_the_first(tmp_path):
    far = bundle(tmp_path / "far", 20, ((19, 0), (19, 1)), ("led-0",))
    near = bundle(tmp_path / "near", 20, ((0, 0), (0, 1)), ("led-0",))
    light = recording(20)
    decided = {}
    for data, at in ((far, 19), (near, 0)):
        loop = DeviceLoop(data)
        now = [0]
        for k in range(20):
            loop.input(sensor(k), lambda k=k, at=at: int(light[now[0]]) if k == at else 0)
        series = []
        for t in range(TICKS):
            now[0] = t
            series.append(loop.tick().decisions[0])
        decided[at] = series
    assert decided[19] == decided[0]


FOURTEEN_NODES = tuple((k % SENSORS, (k // SENSORS) % len(BANKS)) for k in range(14))


def test_health_names_and_mutes_a_stuck_sensor_on_a_device_of_fourteen_nodes(tmp_path):
    loop = DeviceLoop(bundle(tmp_path, SENSORS, FOURTEEN_NODES, ("led-0",), health=True))
    moving, now, night = recording(1), [0], None
    loop.input(sensor(0), lambda: int(moving[now[0]]))
    loop.input(sensor(1), lambda: 1234)
    for t in range(700):                                                    # the day is 600 ticks: one night
        now[0] = t
        night = loop.tick().night or night
    lines = night.health.nodes
    assert [line.sender for line in lines] == [p.sender_id for p in loop.bundle.parts if p.kind == "node"]
    assert len(lines) == 14 and night.health.named == [sensor(1)]
    assert night.health.muted == [line.sender for line in lines if line.input == sensor(1)]
