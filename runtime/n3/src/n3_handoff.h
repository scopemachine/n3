/* A feedback call handed from any one task or interrupt to the ticking one (arithmetic.md, 16d): a count and the
 * value the caller alone writes, and the count the tick took last, which the tick alone writes. */
#ifndef N3_HANDOFF_H
#define N3_HANDOFF_H

#include <stdint.h>

/* GCC's and Clang's atomic builtins, which C99 code may use; a port for another compiler defines all four. */
#ifndef N3_LOAD_ACQUIRE
#ifdef __ATOMIC_ACQUIRE
#define N3_LOAD_ACQUIRE(at) __atomic_load_n((at), __ATOMIC_ACQUIRE)
#define N3_LOAD_RELAXED(at) __atomic_load_n((at), __ATOMIC_RELAXED)
#define N3_STORE_RELEASE(at, value) __atomic_store_n((at), (value), __ATOMIC_RELEASE)
#define N3_STORE_RELAXED(at, value) __atomic_store_n((at), (value), __ATOMIC_RELAXED)
#else
#error "n3_handoff.h: define N3_LOAD_ACQUIRE, N3_LOAD_RELAXED, N3_STORE_RELEASE and N3_STORE_RELAXED (16d)"
#endif
#endif

typedef struct {
    uint32_t given, taken; /* the caller's count; the count the tick took last */
    int32_t value;         /* what the last call carried, for a kind that carries one */
} n3_handoff_t;

/* A call that carries nothing (a press, a forget, a taught, a reference): the count, one more. */
static inline void n3_handoff_give_call(n3_handoff_t *h)
{
    N3_STORE_RELEASE(&h->given, N3_LOAD_RELAXED(&h->given) + 1u);
}

/* 1 when calls came since the last take, which counts them once; else 0. */
static inline int n3_handoff_take_call(n3_handoff_t *h)
{
    const uint32_t given = N3_LOAD_ACQUIRE(&h->given);
    if (given == h->taken) {
        return 0;
    }
    h->taken = given;
    return 1;
}

/* A call that carries a value: the count odd while the value is written, even after. A count left odd by a broken
 * rule (two callers at once) is made even by the next call. */
static inline void n3_handoff_give_value(n3_handoff_t *h, int32_t value)
{
    const uint32_t odd = N3_LOAD_RELAXED(&h->given) | 1u;
    N3_STORE_RELAXED(&h->given, odd);
    N3_STORE_RELEASE(&h->value, value);
    N3_STORE_RELEASE(&h->given, odd + 1u);
}

/* 1 and the last value given since the last take; 0 when none came, or when a call lands while the value is read,
 * which then waits for the next take. */
static inline int n3_handoff_take_value(n3_handoff_t *h, int32_t *value)
{
    const uint32_t given = N3_LOAD_ACQUIRE(&h->given);
    int32_t read;
    if (given == h->taken || (given & 1u) != 0) {
        return 0;
    }
    read = N3_LOAD_ACQUIRE(&h->value);
    if (N3_LOAD_RELAXED(&h->given) != given) {
        return 0;
    }
    h->taken = given;
    *value = read;
    return 1;
}

#endif /* N3_HANDOFF_H */
