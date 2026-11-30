/* The standard set: every front plug-in n³ ships. */
#include "n3_plugins.h"

static const n3_front_plugin_t *const standard[] = {&n3_conv_plugin, &n3_leaky_bank_plugin};

const n3_plugins_t n3_standard_plugins = {standard, (uint8_t)(sizeof standard / sizeof standard[0])};
