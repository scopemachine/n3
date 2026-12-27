/* The front plug-ins a runtime offers when it opens a node or a device: `graph`, n³'s operations (decision 51), and in
 * the folder `n3 build` writes for a firmware also the cores of the device's intakes (n3_core.h), so a firmware opens its
 * bundle with n3_standard_plugins whatever its project brings. */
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
