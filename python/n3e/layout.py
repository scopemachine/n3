"""Bytes as the spec lays them out: little-endian, arrays aligned from the start of their section or blob."""
import numpy as np


def pad(data, align=4):
    return data + bytes(-len(data) % align)


def array_bytes(a, dtype, align=4):
    return pad(np.ascontiguousarray(a, np.dtype(dtype).newbyteorder("<")).tobytes(), align)


class Cursor:
    """Reads a payload front to back; ValueError when it runs out."""

    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, layout):
        if self.at + layout.size > len(self.data):
            raise ValueError("cut short")
        values = layout.unpack_from(self.data, self.at)
        self.at += layout.size
        return values

    def array(self, dtype, count, shape=None, align=4):
        dtype = np.dtype(dtype).newbyteorder("<")
        size = count * dtype.itemsize
        if self.at + size > len(self.data):
            raise ValueError("cut short")
        values = np.frombuffer(self.data, dtype, count, self.at).astype(dtype.newbyteorder("="))
        self.at += size
        self.at += -self.at % align
        return values.reshape(shape) if shape else values

    def rest(self):
        rest, self.at = bytes(self.data[self.at:]), len(self.data)
        return rest
