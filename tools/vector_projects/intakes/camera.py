"""The camera board's intakes: views of one frame (spec/deployment.md, "Intakes"; decision 71)."""
from n3e.v1 import Frame, Intake, ops


class CameraMean(Intake):
    """The frame's average colour, pooled and summed."""
    takes = Frame("camera", (8, 8, 3))

    def runs(self, x, build):
        return {"channels": ops.sum_space(ops.avgpool2(x))}


class CameraPeak(Intake):
    """The brightest of each 2 x 2, pooled and summed."""
    takes = Frame("camera", (8, 8, 3))

    def runs(self, x, build):
        return {"channels": ops.sum_space(ops.avgpool2(ops.maxpool2(x)))}


class CameraChange(Intake):
    """What each pixel has gained and lost against its recent past, near and far: four units a pixel, 512 in one port, a
    view no radio frame carries (arithmetic.md, 11; decision 93)."""
    takes = Frame("camera", (8, 16, 1))

    def runs(self, x, build):
        pasts = [ops.leaky(x, shift) for shift in (1, 4)]
        return {"change": ops.concat(*[ops.positive(v) for past in pasts for v in (ops.sub(x, past), ops.sub(past, x))])}
