/* The front plug-ins n³ ships (spec/plugins/), written as any plug-in is: against n3.h alone. A runtime offers the
 * ones it wants when it opens a node; n3_standard_plugins offers them all. */
#ifndef N3_PLUGINS_H
#define N3_PLUGINS_H

#include "n3.h"

#ifdef __cplusplus
extern "C" {
#endif

#define N3_CONV_COLUMNAR 1 /* conv's port ids (spec/plugins/conv.md) */
#define N3_CONV_WIDE 2

#define N3_LEAKY_BANK_LEVEL 1 /* the leaky bank's (spec/plugins/leaky-bank.md) */
#define N3_LEAKY_BANK_CHANGE 2
#define N3_LEAKY_BANK_JITTER 3
extern const n3_front_plugin_t n3_conv_plugin;       /* spec/plugins/conv.md */
extern const n3_front_plugin_t n3_leaky_bank_plugin; /* spec/plugins/leaky-bank.md */
extern const n3_plugins_t n3_standard_plugins;

#ifdef __cplusplus
}
#endif

#endif /* N3_PLUGINS_H */
