"""The front plug-ins n³ ships; importing this package registers them in this runtime (decision 51: `graph` is the
only one; `conv` and `leaky_bank` are graphs built by their modules)."""
from n3.front import register
from n3.graph import GRAPH

STANDARD = (GRAPH,)

for _plugin in STANDARD:
    register(_plugin)
