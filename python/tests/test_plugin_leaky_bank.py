"""plugins/n3_leaky_bank/leaky-bank.md as a graph (decision 51): leaky integrators of a scalar stream and the jitter
around the fastest, with a state, built by LeakyBank and run on the `graph` plug-in."""
import numpy as np

from n3.front import run_front, start_front, step_front
from n3.plugins.leaky_bank import (LEVEL_TOP, PORT_CHANGE, PORT_JITTER, PORT_LEVEL, LeakyBank, LeakyBankParams,
                           port_segments, probe_bank, shift_for)

PROBE = LeakyBankParams(shifts=(1, 4, 6, 8, 10, 12, 14, 16), jitter_shifts=(6, 10))


def reference(params, stream):
    """The rule as the spec writes it, in plain integers: per byte, the level, the changes and the jitters."""
    m, j, rows = None, None, []
    for b in stream:
        x = int(b) * 256
        if m is None:
            m, j = [x] * len(params.shifts), [0] * len(params.jitter_shifts)
        m = [mk + ((x - mk) >> s) for mk, s in zip(m, params.shifts)]
        d = abs(x - m[0])
        j = [jk + ((d - jk) >> t) for jk, t in zip(j, params.jitter_shifts)]
        rows.append([m[0]] + [max(0, m[0] - mk) for mk in m[1:]] + [max(0, mk - m[0]) for mk in m[1:]] + j)
    return np.array(rows)


def light(n, seed=0):
    """A stream with steps, a ramp and noise, as a light over a few minutes."""
    rng = np.random.default_rng(seed)
    base = np.concatenate([np.full(n // 3, 40), np.linspace(40, 220, n // 3), np.full(n - 2 * (n // 3), 90)])
    return np.clip(base + rng.normal(0, 6, n), 0, 255).astype(np.uint8)


def bank_of(params):
    return LeakyBank.of(params).make()[0]


def test_it_gives_the_specs_rule_bit_for_bit():
    bank, stream = bank_of(PROBE), light(3000)
    assert np.array_equal(np.hstack(run_front(bank, stream.reshape(-1, 1, 1, 1))), reference(PROBE, stream))


def test_a_sequence_cut_in_two_with_its_state_carried_is_the_same_sequence():
    bank, stream = bank_of(PROBE), light(600, seed=1).reshape(-1, 1, 1, 1)
    first, state = step_front(bank, stream[:250], start_front(bank))
    second, _ = step_front(bank, stream[250:], state)
    assert np.array_equal(np.vstack([np.hstack(first), np.hstack(second)]), np.hstack(run_front(bank, stream)))


def test_the_probes_bank_declares_17_units_in_three_ports():
    d = bank_of(PROBE).declared
    assert d.input_shape == (1, 1, 1) and (d.ports[0].port_id, d.ports[1].port_id,
                                           d.ports[2].port_id) == (PORT_LEVEL, PORT_CHANGE, PORT_JITTER)
    assert [(p.port_id, p.units, p.largest) for p in d.ports] == [
        (PORT_LEVEL, 1, LEVEL_TOP), (PORT_CHANGE, 14, LEVEL_TOP), (PORT_JITTER, 2, LEVEL_TOP)]


def test_the_bank_keeps_a_state_and_runs_beside_its_input():
    d = bank_of(PROBE).declared
    assert d.state_bytes == 44 and d.scratch_bytes > 0


def test_with_no_jitter_there_is_no_jitter_port():
    d = bank_of(LeakyBankParams(shifts=(0, 3), jitter_shifts=())).declared
    assert [p.port_id for p in d.ports] == [PORT_LEVEL, PORT_CHANGE] and d.state_bytes == 12


def test_the_harshest_stream_stays_within_the_declared_ranges():
    stream = np.tile(np.array([0, 255], np.uint8), 500).reshape(-1, 1, 1, 1)
    run_front(bank_of(LeakyBankParams((0, 16), (0, 16))), stream)     # a unit out of range raises


def test_a_time_constant_becomes_the_nearest_power_of_two_steps():
    assert [shift_for(tau, 0.1) for tau in (0.2, 1.6, 6.4, 25.6, 102, 410, 1640, 6550)] == [1, 4, 6, 8, 10, 12, 14, 16]
    assert shift_for(0.05, 0.1) == 0 and probe_bank(0.1) == PROBE


def test_each_port_is_one_segment_whose_unit_is_a_256th_of_an_input_step():
    bank = bank_of(PROBE)
    assert port_segments(bank) == (((1, 1 / 256, LEVEL_TOP),), ((14, 1 / 256, LEVEL_TOP),), ((2, 1 / 256, LEVEL_TOP),))


def test_derived_memory_covers_the_reaction_window_and_stays_inside_it():
    from n3.plugins.leaky_bank import DERIVED_SHIFTS, derived_shifts, derived_taus
    assert DERIVED_SHIFTS == (1, 4, 6, 8)
    assert derived_shifts(30, 0.1) == (1, 4, 6, 8)
    assert derived_taus(30, 0.1) == (0.2, 1.6, 6.4, 25.6)
    assert derived_shifts(5, 0.1) == (1, 4)
    assert derived_shifts(0.3, 0.1) == (1,)
    with __import__("pytest").raises(ValueError):
        derived_shifts(0, 0.1)
