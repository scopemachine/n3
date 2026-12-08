"""The demo's camera node types: two views of one frame (spec/deployment.md, "Node types"; decision 71)."""
from n3.v1 import Frame, FrontV1, NodeV1
from n3 import ops

SHAPE = (8, 8, 3)


class MeanFront(FrontV1):
    shape = SHAPE

    def build(self, x):
        return {"view": ops.sum_space(ops.avgpool2(x))}


class PeakFront(FrontV1):
    shape = SHAPE

    def build(self, x):
        return {"view": ops.sum_space(ops.avgpool2(ops.maxpool2(x)))}


class CameraMean(NodeV1):
    """The frame's average colour, pooled and summed."""
    reads = Frame("camera", SHAPE)

    def front(self, build):
        return MeanFront()


class CameraPeak(NodeV1):
    """The brightest of each 2 x 2, pooled and summed."""
    reads = Frame("camera", SHAPE)

    def front(self, build):
        return PeakFront()
