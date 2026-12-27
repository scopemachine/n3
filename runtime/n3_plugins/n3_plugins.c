/* n³'s own set: `graph` (decision 51). `n3 build` writes a device's in its place when its intakes have cores of their own. */
#include "n3_plugins.h"

static const n3_front_plugin_t *const standard[] = {&n3_graph_plugin};

const n3_plugins_t n3_standard_plugins = {N3_PLUGINS_SIZES, standard, (uint8_t)(sizeof standard / sizeof standard[0])};
