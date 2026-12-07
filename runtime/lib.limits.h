/* The host library's limits (runtime/Makefile, lib): room for any device a bundle can describe (bundle.md, 17: 13
 * parts, 16 names, 255 nights of commissioning), so n3's Python side runs every project. A firmware's come from
 * n3 build instead (deployment.md, "A device's limits"). */
#ifndef N3_LIB_LIMITS_H
#define N3_LIB_LIMITS_H
#define N3_DEVICE_MAX_NODES 13
#define N3_DEVICE_MAX_READERS 13
#define N3_DEVICE_MAX_NATURAL 13
#define N3_DEVICE_MAX_ACTING 13
#define N3_DEVICE_SCRATCH 65536
#define N3_MAX_HEALTH_NODES 13
#define N3_MAX_COMMISSIONING 255
#define N3_DEVICE_MAX_NAMES 16
#endif /* N3_LIB_LIMITS_H */
