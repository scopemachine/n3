/* The front plug-ins n³ ships (plugins/): `graph` alone (decision 51). A runtime offers the ones it wants when it
 * opens a node from the set it is handed; n3_standard_plugins offers them all, with the runtime's own
 * n3_graph_plugin. An operation the set cannot say stays possible as an operation plug-in against n3.h alone. */
#ifndef N3_PLUGINS_H
#define N3_PLUGINS_H

#include "n3.h"

#ifdef __cplusplus
extern "C" {
#endif

extern const n3_plugins_t n3_standard_plugins;

#ifdef __cplusplus
}
#endif

#endif /* N3_PLUGINS_H */
