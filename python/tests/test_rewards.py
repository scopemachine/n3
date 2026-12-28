"""An output's reward (spec/deployment.md, "[[rewards]]"; critics/reward.md, 2; arithmetic.md, 16h): the firmware says what
the device did and what it felt, and the critic in the device, n³'s own or a project's in C (outside/driver), says which way
the output erred."""
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from n3e import firmware, seen
from n3e.bundle import DeviceFeedback, DeviceReward, read_device_bundle, write_device_bundle
from n3e.critics.reward import Critic, Settings
from n3e.deployment import NotStated, parse
from n3e.project import build_project
from n3e.runtime import C, DeviceLoop, N3Error
from tests.test_acting import ROBOT, WHEEL, acting_device, run, wired_loop

OUTSIDE = Path(__file__).resolve().parent / "outside"
LEARNED = Settings(readings=2, acts=2, horizon=1, own_effect="learned")      # it judges from its 64th tick on (reward.md, 6)
FEEDBACK = (DeviceFeedback("button-1", 0, None, "press"), DeviceFeedback("hand", 1, None, "target"),
            DeviceFeedback("line", 1, None, "side"))


def bumper(settings=LEARNED, name="bumper", output=1, reads=(0, 1), acts=("near", "far"), critic="reward",
           version=C.N3_REWARD_VERSION):
    return DeviceReward(name, output, reads, acts, critic, version,
                        settings.blob() if isinstance(settings, Settings) else settings)


def rewarded(*rewards, feedback=FEEDBACK):
    device = read_device_bundle(acting_device(feedback))
    return write_device_bundle(replace(device, rewards=rewards or (bumper(),)))


def lights(seed=3):
    """Two lights as a device might sense them: each wanders, and jumps now and then."""
    rng = np.random.default_rng(seed)
    walk = np.clip(120 + np.cumsum(rng.integers(-6, 7, (900, 2)), 0) + 60 * (rng.random((900, 2)) < 0.02), 0, 255)
    return walk.astype(int)


def skip(loop, ticks):
    if ticks:
        loop.missed(ticks)


def taught(bundle, sensed):
    """A device taught to follow the first light, then left to act for a while."""
    loop, clock, _ = wired_loop(bundle)
    for k, name in enumerate(loop.bundle.inputs):
        loop.input(name, lambda k=k: int(sensed[clock[0], k]))
    hand = loop.feedback("hand")
    run(loop, clock, 100, lambda loop, t: loop.target(hand, int(sensed[t - 1, 0]) - 120))
    loop.taught("wheel")
    run(loop, clock, 10)
    return loop, clock


# --- n³'s own critic ------------------------------------------------------------------------------------------------

def happenings(ticks, seed=4):
    """Per tick, what was done, [(act, toward)], and what was felt."""
    rng = np.random.default_rng(seed)
    done = [[(int(rng.integers(2)), int(rng.integers(-1, 2))) for _ in range(rng.integers(1, 4))]
            if rng.random() < 0.15 else [] for _ in range(ticks)]
    felt = [int(rng.integers(-3, 0)) if rng.random() < 0.08 else 0 for _ in range(ticks)]
    return done, felt


def test_the_critic_in_the_device_moves_the_output_as_one_beside_it_does_through_the_side_door():
    """Before rewards were a device's, a firmware ran the critic itself and handed its side over by n3_device_side: the
    device's own does the same, tick for tick, in what it judges, acts and learns, ticks skipped or not."""
    sensed, (done, felt) = lights(), happenings(600)
    gaps = np.random.default_rng(5).choice([0, 0, 0, 0, 0, 0, 1, 3, 40], 600).tolist()
    inside, clock = taught(rewarded(), sensed)
    outside, beside = taught(acting_device(), sensed)
    critic, line = Critic(LEARNED), outside.feedback("line")
    acts, reward = [inside.act_index(name) for name in ("near", "far")], inside.reward_index("bumper")
    for t in range(clock[0]):
        critic.step(sensed[t, :2], 0, [0, 0], [0, 0])               # the device's has listened since the first tick
    judged = 0
    for t in range(600):
        for act, toward in done[t]:
            inside.did(acts[act], toward)
        inside.reward(reward, felt[t])
        counts = [sum(act == k for act, _ in done[t]) for k in range(2)]
        toward = [int(np.sign(sum(s for act, s in done[t] if act == k))) for k in range(2)]
        report = critic.step(sensed[clock[0], :2], felt[t], counts, toward, gaps[t])
        if report.side:
            outside.side(line, report.side)
        skip(inside, gaps[t])
        skip(outside, gaps[t])
        (mine,), (its,) = run(inside, clock, 1), run(outside, beside, 1)
        assert mine.rewards["bumper"] == report and mine.acting["wheel"] == its.acting["wheel"]
        assert ("wheel" in mine.judged) == ("line" in its.sides)
        judged += "wheel" in mine.judged
    assert judged > 20


def reports(tell, ticks=60, reading=None):
    """What n³'s own critic says of each tick: two devices whose critics were told the same say the same."""
    sensed = lights()
    loop, clock = taught(rewarded(), sensed)
    if reading is not None:
        loop.input(loop.bundle.inputs[0], lambda: reading(clock[0]))
    out = run(loop, clock, ticks, lambda loop, t: tell(loop, t - 110))
    return [tick.rewards["bumper"] for tick in out]


def hurt_as(did):
    """`did` and a hurt, once, on the fifth tick."""
    def tell(loop, t):
        if t == 5:
            did(loop)
            loop.reward(0, -40)
    return tell


def test_what_was_near_on_both_sides_at_once_is_near_on_neither():
    both = reports(hurt_as(lambda loop: (loop.did(0, 1), loop.did(0, -1))))
    unknown = reports(hurt_as(lambda loop: (loop.did(0), loop.did(0))))
    higher, lower = (reports(hurt_as(lambda loop, s=s: loop.did(0, s))) for s in (1, -1))
    assert both == unknown and both[5].judged and not any(report.side for report in both)
    assert higher[5].side == 1 and lower[5].side == -1               # it hurt there: the output erred towards it


def test_what_is_felt_before_a_tick_adds_up_and_is_cut_at_the_most_a_critic_takes():
    def felt(*values):
        return reports(lambda loop, t: [loop.reward(0, value) for value in values] if t == 5 else None)
    assert felt(-100, -100) == felt(-200) and felt(30, -30) == felt(0)
    assert felt(-200, -200) == felt(-255) and felt(255, 255, 255) == felt(255)


@pytest.mark.parametrize("skipped", [0, 3, 10 ** 6])
def test_ticks_that_were_skipped_lose_nothing_that_was_done_or_felt(skipped):
    """The first thing it ever felt, so all of the verdict is what was felt: -9, near where a higher value goes."""
    loop, clock = taught(rewarded(), lights())
    loop.did(0, 1)
    loop.reward(0, -9)
    skip(loop, skipped)
    (after,) = run(loop, clock, 1)
    assert after.rewards["bumper"].verdict == -9 << 19 and after.rewards["bumper"].side == 1      # horizon 1: half, in 2^-20
    assert after.judged == ("wheel",)


def test_a_reading_past_what_a_critic_takes_is_its_most():
    most = C.N3_REWARD_READING_MAX
    past = reports(lambda loop, t: None, reading=lambda t: most + 5000 if t % 7 else -most - 9)
    assert past == reports(lambda loop, t: None, reading=lambda t: most if t % 7 else -most)


def test_a_verdict_goes_before_the_side_of_a_line_and_the_line_counts_on_every_other_tick():
    """Two say which way the wheel erred: when a bump is judged its verdict counts, not the line's of the same tick."""
    sensed, (done, felt) = lights(), happenings(300)
    loop, clock = taught(rewarded(), sensed)
    line = loop.feedback("line")

    def each(loop, t):
        for act, toward in done[t - 110]:
            loop.did(act, toward)
        loop.reward(0, felt[t - 110])
        loop.side(line, 1)
    ticks = run(loop, clock, 300, each)
    verdicts = [tick for tick in ticks if tick.judged]
    assert len(verdicts) > 10 and not any(tick.sides for tick in verdicts)
    assert all(tick.sides == ("line",) for tick in ticks if not tick.judged)


def test_until_it_acts_an_output_is_not_moved_by_what_is_felt():
    loop, clock, acted = wired_loop(rewarded())
    ticks = run(loop, clock, 40, lambda loop, t: (loop.did(0, 1), loop.reward(0, -5)))
    assert not any(tick.judged for tick in ticks) and acted == [WHEEL.safe] * 40


def test_a_name_or_a_value_the_device_does_not_have_is_refused():
    loop, _, _ = wired_loop(rewarded())
    with pytest.raises(KeyError, match="nearby"):
        loop.act_index("nearby")
    with pytest.raises(KeyError, match="bump"):
        loop.reward_index("bump")
    for wrong in (lambda: loop.did(2, 0), lambda: loop.did(-1, 0), lambda: loop.did(0, 2), lambda: loop.reward(1, 1),
                  lambda: loop.reward(0, 256), lambda: loop.reward(0, -256)):
        with pytest.raises(N3Error, match="ARGUMENT"):
            wrong()


# --- its section (bundle.md, 19) ------------------------------------------------------------------------------------

def test_a_reward_is_read_back_as_it_was_written_and_a_device_without_one_has_no_section():
    second = bumper(Settings(0, 1, 5, "declared", ((),)), "taste", 1, (), ("lick",))
    assert read_device_bundle(rewarded(bumper())).rewards == (bumper(),)
    assert read_device_bundle(rewarded(second)).rewards == (second,)
    assert len(rewarded()) > len(acting_device()) and read_device_bundle(acting_device()).rewards == ()


@pytest.mark.parametrize("wrong", [
    (bumper(output=0),),                                               # an output that decides
    (bumper(output=2),),                                               # one the device does not have
    (bumper(reads=(0, 4)),),                                           # an input it does not have
    (bumper(reads=(1, 1)),),                                           # one read twice
    (bumper(acts=("near", "near")),),
    (bumper(acts=()),),
    (bumper(), bumper(name="other", acts=("c", "d"))),                 # two for one output
    (bumper(Settings(2, 2, 13, "learned")),),                          # beyond the horizon it holds
    (bumper(Settings(2, 1, 6, "declared", ((0,),))),),                 # what one act changes, of two
    (bumper(LEARNED.blob()[:2] + b"\1\0"),),                           # a reserved byte
])
def test_a_reward_no_device_can_judge_is_refused(wrong):
    try:
        bundle = rewarded(*wrong)
    except (ValueError, N3Error):
        return
    with pytest.raises((ValueError, N3Error)):
        DeviceLoop(bundle)


def test_a_reward_needs_the_step_its_output_is_moved_by():
    device = read_device_bundle(rewarded())
    from n3e.bundle import read_bundle
    from n3e.parts import ReaderParts, reader_to_bundle
    wheel = next(p for p in device.parts if p.kind == "reader" and p.index == 1)
    read = read_bundle(wheel.bundle)
    still = reader_to_bundle(ReaderParts(read.receiver, read.resolver, read.learning, replace(read.act, side_step=0)))
    parts = tuple(replace(p, bundle=still) if p is wheel else p for p in device.parts)
    with pytest.raises(ValueError, match="side step"):
        read_device_bundle(write_device_bundle(replace(device, parts=parts, feedback=FEEDBACK[:2])))


def test_a_critic_that_is_not_here_is_refused_by_the_device_and_its_place_told():
    with pytest.raises(N3Error, match="UNSUPPORTED.*reward 0"):
        DeviceLoop(rewarded(bumper(critic="whims", version=7)))
    with pytest.raises(N3Error, match="UNSUPPORTED.*reward 0"):
        DeviceLoop(rewarded(bumper(version=2)))


# --- a project's file -----------------------------------------------------------------------------------------------

REWARDED = ROBOT.replace("[[devices]]", """[[rewards]]
name = "bumper"
output = "steer"
side_step = 100
delay_s = 3
reads = ["camera"]
acts = ["near"]

[[devices]]""")


def test_a_reward_loads_as_the_project_states_it():
    (bumper,) = parse(REWARDED).rewards
    assert (bumper.name, bumper.output, bumper.side_step, bumper.delay_s) == ("bumper", "steer", 100, 3)
    assert (bumper.reads, bumper.acts, bumper.changes, bumper.critic) == (("camera",), ("near",), None, None)
    (declared,) = parse(REWARDED.replace('acts = ["near"]', 'acts = ["near"]\nchanges = { near = ["camera"] }')).rewards
    assert declared.changes == {"near": ("camera",)}
    assert parse(REWARDED.replace('reads = ["camera"]\n', "")).rewards[0].reads == ()


@pytest.mark.parametrize("change, message", [
    (('name = "bumper"\n', ""), "name"),
    (('output = "steer"\nside_step', 'output = "horn"\nside_step'), "horn"),
    (("side_step = 100\ndelay_s", "delay_s"), "side_step"),
    (("side_step = 100\ndelay_s", "side_step = 50\ndelay_s"), "line"),                 # the output's other side: one step
    (("delay_s = 3", "delay_s = -1"), "delay_s"),
    (('reads = ["camera"]', 'reads = ["sonar"]'), "sonar"),
    (('acts = ["near"]', "acts = []"), "acts"),
    (('acts = ["near"]', 'acts = ["near"]\nchanges = { far = ["camera"] }'), "far"),
    (('acts = ["near"]', 'acts = ["near", "far"]\nchanges = { near = ["camera"] }'), "far"),
    (('acts = ["near"]', 'acts = ["near"]\nchanges = { near = ["sonar"] }'), "sonar"),
    (('acts = ["near"]', 'acts = ["near"]\ncritic_args = { a = 1 }'), "critic_args"),
    (("range = [0, 255]", "range = [0, 4000000]"), "4000000"),
])
def test_what_a_reward_states_wrongly_is_refused(change, message):
    with pytest.raises(ValueError, match=message):
        parse(REWARDED.replace(*change))


def test_a_reward_is_for_an_output_that_acts_and_reads_its_own_device():
    deciding = REWARDED.replace("acts = true\nrange = [-1000, 1000]\nsafe = 0\nslew_per_s = 2000\n",
                                'classes = ["left", "right"]\n').replace('kind = "target"\n', "")
    line = deciding[deciding.index('[[feedback]]\noutput = "steer"\nfrom = "line"'):deciding.index("[[rewards]]")]
    with pytest.raises(ValueError, match="acts"):
        parse(deciding.replace(line, ""))
    elsewhere = REWARDED.replace("[[outputs]]", '[[inputs]]\nname = "sonar"\nkind = "distance"\nrange = [0, 9]\n\n[[outputs]]')
    elsewhere = elsewhere.replace('reads = ["camera"]', 'reads = ["sonar"]') + '\n[[devices]]\nname = "mast"\ninputs = ["sonar"]\n'
    with pytest.raises(ValueError, match="sonar"):
        parse(elsewhere)


# --- a project's critic, in C of its own ----------------------------------------------------------------------------

@pytest.fixture
def driver(tmp_path):
    for name in [n for n in sys.modules if n.split(".")[0] in ("intakes", "critics")]:
        del sys.modules[name]
    return Path(shutil.copytree(OUTSIDE / "driver", tmp_path / "driver"))


def driving(device, whiskers=lambda t: (0, 0)):
    loop, clock = DeviceLoop(device.device_bundle()), [0]
    loop.input("ahead", lambda: 100)
    for k, name in enumerate(("whisker-left", "whisker-right")):
        loop.input(name, lambda k=k: whiskers(clock[0])[k])
    loop.output("wheel", lambda value: None)
    hand = loop.feedback("hand")
    run(loop, clock, 60, lambda loop, t: loop.target(hand, 40))
    loop.taught("wheel")
    run(loop, clock, 10)
    return loop, clock


def test_a_projects_critic_judges_from_what_was_done_felt_and_sensed(driver):
    """Bumped with something near on the right (a higher value goes there), the wheel erred high, and turns lower."""
    (device,) = build_project(driver / "n3.toml")
    loop, clock = driving(device, whiskers=lambda t: (1, 0) if t >= 200 else (0, 0))
    near, bumped = loop.act_index("near"), loop.reward_index("bumper")
    before = run(loop, clock, 1)[-1].acting["wheel"].value
    loop.did(near, 1)
    run(loop, clock, 2)
    loop.reward(bumped, -1)
    (after,) = run(loop, clock, 1)
    assert after.judged == ("wheel",) and after.rewards["bumper"].side == 1
    assert after.acting["wheel"].value < before
    run(loop, clock, 9)                                             # longer than it waits: nothing is near any more
    loop.reward(bumped, -1)
    assert run(loop, clock, 1)[0].rewards["bumper"].side == 0
    run(loop, clock, 200 - clock[0])
    loop.did(near)                                                  # the firmware does not know where: the whisker does
    loop.reward(bumped, -1)
    (felt,) = run(loop, clock, 1)
    assert felt.rewards["bumper"].side == -1 and felt.judged == ("wheel",)


@pytest.mark.parametrize("skipped, side", [(0, 1), (1, 1), (2, 0), (50, 0)])
def test_a_projects_critic_is_told_of_a_gap_and_judges_by_the_time_that_passed(driver, skipped, side):
    """It waits 0.3 s, three ticks: something is near, and the bump comes 2 + `skipped` ticks after it was told."""
    (device,) = build_project(driver / "n3.toml")
    loop, clock = driving(device)
    loop.did(loop.act_index("near"), 1)
    run(loop, clock, 1)
    skip(loop, skipped)
    run(loop, clock, 1)                                             # told of the gap, with nothing to judge
    loop.reward(loop.reward_index("bumper"), -1)
    assert run(loop, clock, 1)[0].rewards["bumper"].side == side


def test_a_bump_told_as_a_gap_ends_is_about_what_was_near_before_it(driver):
    (device,) = build_project(driver / "n3.toml")
    loop, clock = driving(device)
    loop.did(loop.act_index("near"), 1)
    run(loop, clock, 1)
    loop.reward(loop.reward_index("bumper"), -1)
    loop.missed(1000)
    assert run(loop, clock, 1)[0].rewards["bumper"].side == 1


def test_what_a_projects_critic_keeps_fades_as_its_class_states(driver):
    """Which way what was near lay, +1 or -1, is gone after a tick when it is stated to last none."""
    stating = driver / "critics" / "bumps.py"
    stating.write_text(stating.read_text().replace('"near": None', '"near": 0'))
    (device,) = build_project(driver / "n3.toml")
    loop, clock = driving(device)
    for skipped, side in ((0, 1), (1, 0)):
        loop.did(loop.act_index("near"), 1)
        run(loop, clock, 1)
        skip(loop, skipped)
        run(loop, clock, 1)
        loop.reward(loop.reward_index("bumper"), -1)
        assert run(loop, clock, 1)[0].rewards["bumper"].side == side
    assert {"what": "bumper keeps near", "kind": "echo", "seconds": 0.0} in seen.names(device)["paces"]


def test_its_c_goes_into_the_firmware_and_the_firmware_opens_the_bundle_with_it(driver, tmp_path):
    from tests.test_firmware import compiled
    (device,) = build_project(driver / "n3.toml")
    folder = tmp_path / "car"
    firmware.write([(folder, device)])
    assert "bumps_judge" in (folder / "n3" / "cores" / "bumps" / "bumps.c").read_text()
    (folder / "n3" / "src" / "opens.c").write_text("""#include <stdio.h>
#include "n3.h"
int main(int argc, char **argv)
{
    static uint64_t room[16384];
    size_t needs, len;
    FILE *file = fopen(argv[argc - 1], "rb");
    len = fread(room, 1, sizeof room, file);
    fclose(file);
    return -n3_device_needs((const uint8_t *)room, len, &n3_cores, &needs, NULL);
}
""")
    import subprocess
    subprocess.run([str(compiled(folder, tmp_path / "opens")), str(folder / "car.n3b")], check=True)


@pytest.mark.parametrize("change, message", [
    (("n3.toml", "waits_s = 0.3", "waits_s = 0"), "at least one tick"),
    (("n3.toml", 'reads = ["whisker-left", "whisker-right"]', 'reads = ["whisker-left"]'), "left whisker"),
    (("critics/bumps.py", '"left": 1', '"until": 1'), "left"),
    (("critics/bumps.py", '"waits"', '"wait"'), "waits"),
    (("critics/bumps.py", '    fades = {"near": None, "left": None}\n', ""), "fades does not say"),
    (("critics/bumps.py", '"near": None', '"near": -1'), "fades 'near' in a number of seconds"),
    (("critics/bumps.c", "N3_CRITIC(bumps_t) bumps_critic", "N3_CRITIC(bumps_t) judge"), "bumps_critic"),
    (("critics/bumps.c", ".judge = bumps_judge,", ""), "judge"),
    (("critics/bumps.c", "    n3_kept_u32s_t left;", "    n3_kept_u32s_t left;\n    n3_units_t out;"), "n3_units_t"),
    (("critics/bumps.c", "side = told->felt < 0 && *left > 0 ? *near : 0;", "side = told->feels;"), "does not compile"),
])
def test_what_a_critic_and_its_class_do_not_agree_on_is_told_by_name(driver, change, message):
    file, old, new = change
    text = (driver / file).read_text()
    assert old in text
    (driver / file).write_text(text.replace(old, new))
    with pytest.raises(ValueError, match=message):
        build_project(driver / "n3.toml")


def test_n3s_own_critic_needs_how_late_a_reward_is_felt(driver):
    text = (driver / "n3.toml").read_text().replace('critic = "critics/bumps"\ncritic_args = { waits_s = 0.3 }\n', "")
    (driver / "n3.toml").write_text(text)
    (device,) = build_project(driver / "n3.toml")
    assert device.rewards[0].critic == "reward" and device.critics == ()
    assert run(*driving(device), 1)[0].rewards["bumper"].judged in (0, 1)
    paces = {pace["what"]: (pace["kind"], pace["seconds"]) for pace in seen.names(device)["paces"]}
    marks, trace = paces["the marks of bumper"], paces["the trace of bumper"]
    assert marks[0] == trace[0] == "echo"                           # a mark lasts some 10 ticks; a bump comes 10 ticks late at
    assert marks[1] == pytest.approx(1, abs=0.1) and trace[1] == pytest.approx(1.6, abs=0.1)    # most: its horizon is 32
    assert paces["what is usual to bumper"] == ("usual", 25.6) and paces["the usual surprise of bumper"] == ("usual", 102.4)
    (driver / "n3.toml").write_text(text.replace("delay_s = 1\n", ""))
    with pytest.raises(NotStated, match="rewards.bumper.delay_s"):
        build_project(driver / "n3.toml")
