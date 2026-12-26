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


class ChangeFront(FrontV1):
    """What each pixel has gained and lost against its recent past, near and far: four units a pixel, 512 in one port."""
    shape = (8, 16, 1)

    def build(self, x):
        pasts = [ops.leaky(x, shift) for shift in (1, 4)]
        return {"change": ops.concat(*[ops.positive(v) for past in pasts for v in (ops.sub(x, past), ops.sub(past, x))])}


class CameraChange(NodeV1):
    """Where the frame brightens and where it darkens: a node no radio frame carries (arithmetic.md, 11; decision 93)."""
    reads = Frame("camera", ChangeFront.shape)

    def front(self, build):
        return ChangeFront()
