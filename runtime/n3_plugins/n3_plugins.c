/* The standard set: the `graph` front plug-in n³ ships (decision 51). */
#include "n3_plugins.h"

static const n3_front_plugin_t *const standard[] = {&n3_graph_plugin};

const n3_plugins_t n3_standard_plugins = {N3_PLUGINS_SIZES, standard, (uint8_t)(sizeof standard / sizeof standard[0])};
