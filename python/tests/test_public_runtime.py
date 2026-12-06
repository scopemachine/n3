"""n3.runtime is the public face of the one (C) runtime; n3.parts holds the bundle parts, builder side.

A runtime object is opened from bundle bytes alone; parts reach it only through `from_parts`, so a caller
cannot pass a parts object where bytes are meant by mistake. n3._native is private: it loads the C library.
"""
import pytest

from n3.parts import (ReaderParts, node_from_bundle, node_to_bundle, reader_from_bundle,
                      reader_to_bundle)
from tests.helpers import bank_demo as light_parts


def test_a_node_opens_from_bundle_bytes_and_from_parts_the_same():
    from n3 import runtime
    parts, experience = light_parts()
    bundle = node_to_bundle(parts)
    by_bytes, by_parts = runtime.Node(bundle), runtime.Node.from_parts(parts)
    assert by_bytes.sender_id == by_parts.sender_id == parts.policy.sender_id
    assert by_bytes.step(experience[0]).pack() == by_parts.step(experience[0]).pack()


def test_a_node_refuses_parts_where_bytes_are_meant():
    from n3 import runtime
    parts, _ = light_parts()
    with pytest.raises(TypeError):
        runtime.Node(parts)


def test_a_reader_opens_from_parts():
    from n3 import runtime
    from tests.test_resolver import reader_parts
    parts = reader_parts()
    reader = runtime.Reader.from_parts(parts)
    assert reader.sender_id == parts.policy.sender_id
    assert reader_to_bundle(reader_from_bundle(reader_to_bundle(parts))) == reader_to_bundle(parts)


def test_the_public_face_names_the_runtime_parts():
    from n3 import runtime
    for name in ("Node", "Reader", "Device", "DeviceLoop", "Health", "Liveness", "Rhythm", "Front",
                 "offer", "N3Error", "NodeReport", "ReaderReport", "DeviceTick", "LoopTick"):
        assert hasattr(runtime, name), name


def test_parts_round_trip_a_node_bundle():
    parts, _ = light_parts()
    bundle = node_to_bundle(parts)
    assert node_to_bundle(node_from_bundle(bundle)) == bundle
