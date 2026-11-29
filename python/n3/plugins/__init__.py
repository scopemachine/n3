"""The front plug-ins n³ ships (spec/plugins/); importing this package registers them in this runtime."""
from n3.front import register
from n3.plugins import conv, leaky_bank

STANDARD = (conv.CONV, leaky_bank.LEAKY_BANK)

for _plugin in STANDARD:
    register(_plugin)
