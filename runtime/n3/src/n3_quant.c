/* Requantisation (spec/arithmetic.md, section 2) and the int32 bound every accumulator is checked against. */
#include <limits.h>

#include "n3_internal.h"

int32_t n3_mbqm(int32_t x, int32_t multiplier, int shift)
{
    const int left = shift > 0 ? shift : 0, right = shift > 0 ? 0 : -shift;
    int64_t a = (int64_t)x * ((int64_t)1 << left);
    int32_t high, mask, threshold;

    /* The export guarantees that `a` fits int32; saturating keeps a bundle that breaks the promise harmless. */
    a = a > INT32_MAX ? INT32_MAX : (a < INT32_MIN ? INT32_MIN : a);
    high = (a == INT32_MIN && multiplier == INT32_MIN) ? INT32_MAX
                                                       : (int32_t)((a * multiplier + ((int64_t)1 << 30)) >> 31);
    mask = (int32_t)(((int64_t)1 << right) - 1);
    threshold = (mask >> 1) + (high < 0 ? 1 : 0);
    return (high >> right) + ((high & mask) > threshold ? 1 : 0);
}

int n3_bias_fits(int32_t bias, uint32_t terms, uint64_t largest_term)
{
    const int64_t magnitude = bias < 0 ? -(int64_t)bias : (int64_t)bias;
    if (magnitude > INT32_MAX) {
        return 0;
    }
    return largest_term == 0 || terms <= (uint64_t)(INT32_MAX - magnitude) / largest_term; /* no product to overflow */
}
