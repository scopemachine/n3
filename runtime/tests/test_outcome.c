/* What a class is worth, learnt from a reward (arithmetic.md, 16n), in a world whose answers are known: a creature that sees
 * the ground, which is always there, and a ball, which passes, and stays or jumps.
 *
 *   test_outcome
 */
#include "check.h"
#include "n3.h"
#include "n3_internal.h"
#include "n3_outcome.h"

#define STAY 0
#define JUMP 1
#define HIDE 2
#define NOTHING N3_NO_DECISION
#define GROUND 200
#define BALL 256
#define WINDOW 10u
#define MOST 256u /* the most features its reader reads */

static int8_t start_weights[MOST * 3];
static int32_t start_bias[3];
static n3_reader_t reader;
static n3_reader_state_t state;
static n3_outcome_t outcome;
static uint64_t *reader_memory, *outcome_memory;
static n3_seen_reward_t seen;
static int judged; /* since creature() */

static void creature(uint16_t features, uint8_t classes, uint32_t window)
{
    memset(&reader, 0, sizeof reader);
    reader.receiver.n_features = features;
    reader.receiver.n_classes = classes;
    reader.receiver.weights = start_weights;
    reader.receiver.bias = start_bias;
    reader.learns = 1;
    reader.kind = N3_LEARN_STEPS;
    CHECK(n3_outcome_fits(&reader));
    CHECK(n3_reader_start(&reader, &state, reader_memory, 32768) == N3_OK && n3_outcome_bytes(&reader) <= 32768);
    n3_outcome_start(&reader, &state, &outcome, outcome_memory, window);
    judged = 0;
}

static void born(void)
{
    memset(start_weights, 0, sizeof start_weights);
    memset(start_bias, 0, sizeof start_bias);
    creature(2, 3, WINDOW);
}

/* It sees, and chooses `chosen` there whatever it would have decided. */
static void sees(int16_t ball, uint8_t chosen)
{
    state.input[0] = ball;
    state.input[1] = GROUND;
    state.decision = chosen;
}

/* The next tick comes, after `skipped`: what became of the choice, and what was felt since. */
static void lives_as(const uint8_t *done, int32_t felt, uint32_t skipped)
{
    const n3_open_moment_t *moment;
    n3_outcome_lived(&reader, &state, done, felt, skipped);
    while ((moment = n3_outcome_due(&outcome)) != NULL) {
        n3_outcome_judge(&reader, &state, moment, &seen);
        judged++;
    }
}

static void lives(uint8_t done, int32_t felt, uint32_t skipped)
{
    lives_as(&done, felt, skipped);
}

static double worth_at(int16_t ball, uint8_t c)
{
    const int16_t input[2] = {ball, GROUND};
    int64_t logits[3] = {0, 0, 0};
    n3_outcome_add(&reader, &outcome, input, logits);
    return (double)logits[c] / N3_OUTCOME_ONE;
}

static uint8_t decides(int16_t ball)
{
    const int16_t input[2] = {ball, GROUND};
    return n3_reader_decides(&reader, &state, input);
}

static int near(double a, double b, double by)
{
    return a - b < by && b - a < by;
}

/* Quiet ticks, staying: how its days mostly are. */
static void rests(int ticks)
{
    while (ticks-- > 0) {
        sees(0, STAY);
        lives(STAY, 0, 0);
    }
}

/* It chooses once with a ball there, is busy with it for a window, and feels `felt` in all, in two halves. */
static void meets(uint8_t chosen, int32_t felt)
{
    uint32_t t;
    sees(BALL, chosen);
    lives(chosen, 0, 0);
    for (t = 1; t < WINDOW; t++) {
        lives(NOTHING, t == 3 ? felt / 2 : t == WINDOW - 1u ? felt - felt / 2 : 0, 0);
    }
}

/* --- what it learns -------------------------------------------------------------------------------------------------- */

static void test_a_class_comes_to_be_worth_all_that_follows_it(void)
{
    int k;
    born();
    rests(30);
    for (k = 0; k < 120; k++) {
        meets(JUMP, -7);
        CHECK(seen.chosen == JUMP && seen.felt == -7 && seen.ago == WINDOW);
        rests(20);
    }
    CHECK(near(worth_at(BALL, JUMP), -7, 0.05));
    CHECK(worth_at(BALL, HIDE) == 0); /* what it never chose, it knows nothing of */
}

/* The hit comes while it stands on ground it always stands on: it learns to fear the ball, not the ground. */
static void test_what_is_always_there_is_not_blamed(void)
{
    int k;
    born();
    rests(200);
    for (k = 0; k < 60; k++) {
        meets(STAY, -10);
        rests(60);
    }
    CHECK(worth_at(BALL, STAY) < -8 && near(worth_at(0, STAY), 0, 0.5));
    CHECK(decides(BALL) == JUMP);
}

/* Felt on the window's last tick it is the moment's, on the next one it is not. */
static void test_a_window_ends_when_it_says(void)
{
    uint32_t late;
    for (late = 0; late < 2; late++) {
        uint32_t t;
        born();
        sees(BALL, JUMP);
        for (t = 1; t <= WINDOW + 1u; t++) {
            lives(t == 1 ? JUMP : NOTHING, t == WINDOW + late ? -100 : 0, 0);
        }
        CHECK(judged == 1 && seen.felt == (late ? 0 : -100));
        CHECK((worth_at(BALL, JUMP) < 0) == !late);
    }
}

/* It stays while a ball comes near and passes: one choice, about the ball at its nearest. */
static void test_a_choice_it_holds_is_judged_once_where_it_stood_out_most(void)
{
    static const int16_t passing[] = {100, 300, 200, 30, 0};
    uint32_t t;
    born();
    for (t = 0; t < 400; t++) {
        rests(1);
    }
    judged = 0;
    for (t = 0; t < 5; t++) {
        sees(passing[t], STAY);
        lives(STAY, 0, 0);
    }
    CHECK(judged == 0);
    for (t = 0; t < WINDOW && judged == 0; t++) {
        sees(0, STAY);
        lives(STAY, t == 0 ? -10 : 0, 0);
    }
    CHECK(judged == 1 && seen.felt == -10 && t == WINDOW - 4u); /* a window after the 300, three ticks before the last */
    CHECK(worth_at(300, STAY) < worth_at(100, STAY) && worth_at(100, STAY) < -0.1);
}

/* It stayed, then jumped: what follows is the jump's. */
static void test_a_choice_it_gave_up_is_not_judged(void)
{
    uint32_t t;
    born();
    sees(100, STAY);
    lives(STAY, 0, 0);
    sees(BALL, JUMP);
    lives(JUMP, 0, 0);
    for (t = 0; t < 2u * WINDOW; t++) {
        lives(NOTHING, t == 2 ? 6 : 0, 0);
    }
    CHECK(judged == 1 && seen.chosen == JUMP && seen.felt == 6);
    CHECK(worth_at(100, STAY) == 0 && worth_at(BALL, STAY) == 0);
}

/* A jump carried out is judged although it is back and stays before the window ends. */
static void test_a_choice_it_carried_out_is_judged_after_it_chose_again(void)
{
    born();
    sees(BALL, JUMP);
    lives(JUMP, 0, 0);
    lives(NOTHING, 0, 0);
    rests((int)WINDOW - 3);
    CHECK(judged == 0);
    sees(0, STAY);
    lives(STAY, 4, 0);
    CHECK(judged == 1 && seen.chosen == JUMP && seen.felt == 4);
}

/* What was done, not what was decided: the board had no room there. */
static void test_what_was_done_in_its_place_is_what_it_learns_of(void)
{
    uint32_t t;
    born();
    sees(BALL, JUMP);
    for (t = 0; t < WINDOW; t++) {
        lives(t == 0 ? HIDE : NOTHING, 1, 0);
    }
    CHECK(seen.chosen == HIDE && worth_at(BALL, HIDE) > 0 && worth_at(BALL, JUMP) == 0);
}

/* A reader that heard nothing decided nothing, whatever the firmware says it did. */
static void test_a_tick_that_decided_nothing_opens_no_moment(void)
{
    born();
    sees(BALL, NOTHING);
    lives(JUMP, 0, 0);
    CHECK(outcome.held == 0 && !outcome.started);
}

/* Its senses gone for a tick, with nothing said of it, it was not busy: the choice it held is still one it may give up. */
static void test_a_tick_that_decided_nothing_carries_nothing_out(void)
{
    uint32_t t;
    born();
    sees(100, STAY);
    lives_as(NULL, 0, 0); /* nothing said: what was decided was done */
    CHECK(outcome.held == 1);
    sees(0, NOTHING);
    lives_as(NULL, 0, 0);
    sees(BALL, JUMP);
    lives_as(NULL, 0, 0);
    for (t = 0; t < 2u * WINDOW; t++) {
        lives(NOTHING, 1, 0);
    }
    CHECK(judged == 1 && seen.chosen == JUMP);
}

/* An episode ends by telling its end and skipping a window: all its choices are judged by it, and none waits. */
static void test_a_gap_as_long_as_a_window_ends_every_moment(void)
{
    int k;
    born();
    for (k = 0; k < 3; k++) {
        sees((int16_t)(BALL + 20 * k), JUMP);
        lives(JUMP, 0, 0);
        lives(NOTHING, 0, 0);
    }
    lives(NOTHING, 10, WINDOW);
    CHECK(judged == 3 && outcome.held == 0 && seen.felt == 10);
    lives(NOTHING, -200, UINT32_MAX); /* the next game's end is none of theirs */
    CHECK(judged == 3);
}

static void test_a_gap_beyond_its_counter_is_a_long_time_not_none(void)
{
    born();
    sees(BALL, JUMP);
    lives(JUMP, 3, 0);
    lives(NOTHING, 0, UINT32_MAX);
    CHECK(judged == 1 && seen.felt == 3 && seen.ago == UINT32_MAX);
}

/* Nine choices inside one window, each carried out; the k-th hides, the others jump, and the end is good for all of them. */
static void nine_choices_of_which_hides(int hides)
{
    int k;
    born();
    outcome.window = 1000;
    for (k = 1; k <= N3_OUTCOME_OPEN + 1; k++) {
        sees(BALL, k == hides ? HIDE : JUMP);
        lives(state.decision, 0, 0);
        lives(NOTHING, 0, 0);
    }
    lives(NOTHING, 5, 1000);
}

/* It holds eight choices open: a ninth takes the place of the one before the newest, so the oldest are judged at their end. */
static void test_of_more_choices_than_it_holds_the_oldest_are_still_judged(void)
{
    nine_choices_of_which_hides(1);
    CHECK(judged == N3_OUTCOME_OPEN && worth_at(BALL, HIDE) > 0 && worth_at(BALL, JUMP) > 0);
    nine_choices_of_which_hides(N3_OUTCOME_OPEN - 1);
    CHECK(judged == N3_OUTCOME_OPEN && worth_at(BALL, HIDE) == 0 && worth_at(BALL, JUMP) > 0);
}

/* What another choice would have brought is about the last one carried out, however many wait beside it. */
static void test_what_would_have_come_finds_its_choice_among_more_than_it_holds(void)
{
    int k;
    born();
    outcome.window = 1000;
    for (k = 1; k <= N3_OUTCOME_OPEN; k++) {
        sees(k == N3_OUTCOME_OPEN ? BALL : -BALL, JUMP);
        lives(JUMP, 0, 0);
        lives(NOTHING, 0, 0);
    }
    sees(0, STAY);
    lives(STAY, 0, 0);
    CHECK(outcome.held == N3_OUTCOME_OPEN && n3_outcome_would(&reader, &state, HIDE, 10));
    CHECK(near(worth_at(BALL, HIDE), 5, 0.01) && worth_at(-BALL, HIDE) < 5);
}

/* Choices far closer together than a window: some are judged, each by the whole of its window, and it learns which is right. */
static void test_choices_much_closer_than_a_window_still_teach(void)
{
    const uint32_t window = 40; /* a choice every 2 ticks: 20 of them in it */
    int32_t due[64] = {0};      /* what each comes to bring, just before its window ends */
    uint32_t t, whole = 1;
    int k = 0, before;
    born();
    outcome.window = window;
    for (t = 0; t < 4000; t++) {
        const int32_t felt = due[t % 64];
        due[t % 64] = 0;
        before = judged;
        if (t % 2 == 0) {
            const int comes = (int)(((uint32_t)k++ * 2654435761u) >> 28 & 1u); /* a ball or none, in no order a window repeats */
            const uint8_t chosen = decides(comes ? BALL : 0) == JUMP ? JUMP : STAY;
            sees(comes ? BALL : 0, chosen);
            due[(t + window - 2) % 64] = (chosen == JUMP) == comes ? 20 : -20;
            lives(chosen, felt, 0);
        } else {
            lives(NOTHING, felt, 0);
        }
        whole &= judged == before || seen.ago == window;
    }
    CHECK(judged > 200 && whole);
    CHECK(worth_at(BALL, JUMP) > worth_at(BALL, STAY) && worth_at(0, STAY) > worth_at(0, JUMP));
}

static void test_more_than_a_moment_is_judged_by_counts_as_the_most(void)
{
    uint32_t k, t;
    born();
    for (k = 0; k < 150; k++) {
        sees(BALL, JUMP);
        for (t = 0; t < WINDOW; t++) {
            lives(t == 0 ? JUMP : NOTHING, 255, 0);
        }
        CHECK(seen.felt == 2550);
        rests(20);
    }
    CHECK(near(worth_at(BALL, JUMP), N3_OUTCOME_MAX, 1));
}

/* --- what another class would have brought --------------------------------------------------------------------------- */

static void test_what_would_have_come_undoes_half_of_a_fear_that_has_become_wrong(void)
{
    int k;
    double fear;
    born();
    rests(100);
    for (k = 0; k < 60; k++) {
        meets(STAY, -10);
        rests(20);
    }
    fear = worth_at(BALL, STAY);
    CHECK(fear < -8);
    sees(BALL, JUMP);
    lives(JUMP, 0, 0);
    CHECK(n3_outcome_would(&reader, &state, STAY, 0) == 0); /* not known yet to be carried out */
    CHECK(worth_at(BALL, STAY) == fear);
    lives(NOTHING, 0, 0);
    CHECK(n3_outcome_would(&reader, &state, STAY, 0) == 1);
    CHECK(near(worth_at(BALL, STAY), fear / 2, 0.01) && worth_at(BALL, JUMP) == 0);
}

static void test_what_would_have_come_is_about_nothing_once_the_window_ended(void)
{
    double before;
    born();
    meets(JUMP, -4);
    lives(NOTHING, 0, 0);
    before = worth_at(BALL, STAY);
    CHECK(outcome.held == 0 && n3_outcome_would(&reader, &state, STAY, 9) == 0 && worth_at(BALL, STAY) == before);
}

/* --- what a person says ------------------------------------------------------------------------------------------------ */

static uint32_t next_random(uint32_t *seed)
{
    *seed = *seed * 1664525u + 1013904223u;
    return *seed >> 8;
}

static int told(int16_t ball, uint8_t right, uint16_t units)
{
    const int16_t input[2] = {ball, GROUND};
    const n3_moment_t moment = {input, decides(ball), 0};
    return n3_outcome_told(&reader, &state, &moment, right, units);
}

static double logit_at(int16_t ball, uint8_t c)
{
    return worth_at(ball, c) + (double)(state.bias[c] + (int64_t)state.weights[c] * ball +
                                        (int64_t)state.weights[3 + c] * GROUND) / N3_OUTCOME_ONE;
}

/* Against the best of the rest, whichever that is, and exactly. */
static double leads(int16_t ball, uint8_t c)
{
    double most = -1e9;
    uint8_t k;
    for (k = 0; k < 3; k++) {
        const double said = logit_at(ball, k) - worth_at(ball, k);
        most = k != c && said > most ? said : most;
    }
    return logit_at(ball, c) - worth_at(ball, c) - most;
}

/* Staying costs ten: a word for it that weighs less is outweighed, one that weighs more is obeyed. */
static void test_a_word_counts_as_much_as_its_source_weighs(void)
{
    static const uint16_t units[] = {5, 20};
    int k, which;
    for (which = 0; which < 2; which++) {
        born();
        rests(100);
        for (k = 0; k < 100; k++) {
            meets(STAY, -10);
            rests(20);
        }
        CHECK(near(worth_at(BALL, STAY), -10, 0.1) && decides(BALL) != STAY);
        CHECK(told(BALL, STAY, units[which]) == 1 && leads(BALL, STAY) == units[which]);
        CHECK((decides(BALL) == STAY) == (which == 1));
        CHECK(near(worth_at(BALL, STAY), -10, 0.1)); /* a word is no fact about the world */
        CHECK(told(BALL, STAY, units[which]) == 0);  /* and said again adds nothing */
    }
}

/* The same where another had said "jump" before: what stands against it does not make a word count for more. */
static void test_a_word_against_another_counts_for_no_more(void)
{
    static const uint16_t units[] = {5, 20};
    int k, which;
    for (which = 0; which < 2; which++) {
        born();
        rests(100);
        CHECK(told(BALL, JUMP, units[which]) == 1);
        for (k = 0; k < 100; k++) {
            meets(STAY, -10);
            rests(20);
        }
        CHECK(told(BALL, STAY, units[which]) == 1 && leads(BALL, STAY) <= units[which]);
        CHECK((decides(BALL) == STAY) == (which == 1));
    }
}

static void test_what_it_does_right_needs_no_word(void)
{
    born();
    rests(100);
    CHECK(decides(BALL) == STAY && told(BALL, STAY, 20) == 0 && leads(BALL, STAY) == 0);
    CHECK(told(BALL, JUMP, 20) == 1 && leads(BALL, JUMP) == 20 && decides(BALL) == JUMP);
    CHECK(told(BALL, JUMP, 1000) == 0 && leads(BALL, JUMP) == 20);
}

/* Someone who hits says "stay" each time it does not, after another had it jump. Worth half a hit, it is let near at first and
 * then no more, however often it is said; weighing two, it stays a friend. */
static void test_what_is_felt_wins_over_a_word_that_weighs_less(void)
{
    static const uint16_t units[] = {5, 20};
    int k, which;
    for (which = 0; which < 2; which++) {
        int first = 0, last = 0;
        born();
        rests(100);
        CHECK(told(BALL, JUMP, units[which]) == 1 && decides(BALL) == JUMP);
        for (k = 0; k < 200; k++) {
            uint8_t chosen;
            (void)told(BALL, STAY, units[which]);
            chosen = decides(BALL);
            first += k < 3 && chosen == STAY;
            last += k >= 100 && chosen == STAY;
            meets(chosen, chosen == STAY ? -10 : 0);
            rests(20);
        }
        CHECK(first == 3 && last == (which == 1 ? 100 : 0));
    }
}

/* However often people change their minds, and with what is felt changing under them: the last word holds where it is worth
 * more, and what was said stays within its bounds. */
static void test_the_last_word_holds(void)
{
    uint32_t seed = 3;
    int k;
    uint8_t c;
    born();
    rests(100);
    CHECK(told(BALL, JUMP, 20) == 1 && told(BALL, HIDE, 20) == 1 && told(BALL, STAY, 20) == 1 && decides(BALL) == STAY);
    for (k = 1; k < 30000; k++) {
        const uint8_t right = (uint8_t)(next_random(&seed) % 3u);
        if (k > 300) { /* what each is worth there, as long rewards could have brought it */
            outcome.bias[k % 3] = ((int64_t)(next_random(&seed) % 9u) - 4) * N3_OUTCOME_ONE;
        }
        (void)told(BALL, right, 20);
        CHECK(decides(BALL) == right);
        for (c = 0; c < 3; c++) {
            CHECK(near(logit_at(BALL, c), worth_at(BALL, c), 2.0 / 3 * 20 + 0.01));
        }
    }
    for (c = 0; c < 3; c++) {
        CHECK(near(logit_at(0, c), worth_at(0, c), 3)); /* of the ball, not of everywhere */
    }
}

/* The slow is seen at 60 to 200 and is let near, the fast at 210 to 350 and is jumped from. */
static int16_t a_ball(uint32_t *seed, uint8_t kind)
{
    return (int16_t)((kind == STAY ? 60u : 210u) + next_random(seed) % 141u);
}

/* Two things that look alike, each named where it is wrong: they settle. */
static void test_words_about_things_alike_settle_between_them(void)
{
    uint32_t seed = 1;
    int life, k, right = 0;
    for (life = 0; life < 50; life++) {
        born();
        rests(100);
        for (k = 0; k < 60; k++) {
            const uint8_t kind = (uint8_t)(next_random(&seed) % 2u);
            (void)told(a_ball(&seed, kind), kind, 100);
        }
        for (k = 0; k < 40; k++) {
            right += decides(a_ball(&seed, (uint8_t)(k % 2))) == k % 2;
        }
    }
    printf("test_outcome: two things alike, told apart in %d of 2000\n", right);
    CHECK(right >= 1700);
}

/* The count that shares a word's step is of those that went against others: one about something new counts in full however many
 * did. It stops at its largest, and the share is then the least, which still turns the answer. */
static void test_only_words_that_go_against_others_are_counted(void)
{
    born();
    rests(100);
    CHECK(told(BALL, JUMP, 20) == 1 && state.lessons == 0);
    state.lessons = 1000;
    CHECK(told(-BALL, HIDE, 20) == 1 && leads(-BALL, HIDE) == 20 && state.lessons == 1000);
    state.lessons = 0;
    CHECK(told(BALL, STAY, 20) == 1 && state.lessons == 1);
    CHECK(told(BALL, STAY, 20) == 0 && state.lessons == 1);
    state.lessons = UINT32_MAX;
    CHECK(told(BALL, JUMP, 20) == 1 && state.lessons == UINT32_MAX && decides(BALL) == JUMP);
    CHECK(n3_reader_reset(&reader, &state, 10) == 1 && state.lessons == 429496730u);
    CHECK(n3_reader_forget(&reader, &state) == 1 && state.lessons == 0);
}

/* "Wrong" says which it is not: it is then the best of the others. */
static void test_wrong_means_the_best_of_the_others(void)
{
    const int16_t input[2] = {BALL, GROUND};
    n3_moment_t moment = {input, STAY, 0};
    int k;
    born();
    rests(100);
    for (k = 0; k < 30; k++) {
        meets(HIDE, 2);
        meets(STAY, 8);
        rests(20);
    }
    CHECK(decides(BALL) == STAY && n3_reader_instead(&reader, &state, &moment) == HIDE);
    moment.decision = HIDE;
    CHECK(n3_reader_instead(&reader, &state, &moment) == STAY);
}

/* --- where it starts, and what takes it back --------------------------------------------------------------------------- */

static void test_it_starts_from_its_bundles_readout_and_what_it_feels_corrects_it(void)
{
    int k;
    memset(start_weights, 0, sizeof start_weights);
    memset(start_bias, 0, sizeof start_bias);
    start_weights[JUMP] = 3; /* the ball's: it jumps from one before it learnt anything */
    creature(2, 3, WINDOW);
    CHECK(decides(BALL) == JUMP && decides(0) == STAY && near(worth_at(BALL, JUMP), 3.0 * BALL / 4, 0.001));
    for (k = 0; k < 150; k++) {
        meets(JUMP, -3);
        rests(20);
    }
    CHECK(decides(BALL) == STAY && near(worth_at(BALL, JUMP), -3, 0.1));
    CHECK(told(BALL, HIDE, 9) == 1);
    CHECK(n3_reader_forget(&reader, &state) == 1);
    CHECK(near(worth_at(BALL, JUMP), 3.0 * BALL / 4, 0.001) && logit_at(BALL, HIDE) == 0 && outcome.held == 0 && outcome.started);
}

static void test_a_reset_is_of_what_was_said_alone(void)
{
    int k;
    double felt;
    born();
    rests(50);
    for (k = 0; k < 40; k++) {
        meets(JUMP, 6);
        rests(20);
    }
    felt = worth_at(BALL, JUMP);
    CHECK(told(BALL, HIDE, 40) == 1 && n3_reader_reset(&reader, &state, 10) == 1);
    CHECK(worth_at(BALL, JUMP) == felt && near(leads(BALL, HIDE), 4, 0.01));
}

/* --- its edges ----------------------------------------------------------------------------------------------------------- */

static void test_who_can_learn_so(void)
{
    n3_reader_t other;
    born();
    other = reader, other.receiver.n_features = MOST;
    CHECK(n3_outcome_fits(&other));
    other.receiver.n_features = MOST + 1u;
    CHECK(!n3_outcome_fits(&other));
    other = reader, other.receiver.n_classes = 1;
    CHECK(!n3_outcome_fits(&other));
    other = reader, other.kind = N3_LEARN_EXAMPLES;
    CHECK(!n3_outcome_fits(&other));
    other = reader, other.rebase_shift = 6;
    CHECK(!n3_outcome_fits(&other));
    other = reader, other.confirm = 1;
    CHECK(!n3_outcome_fits(&other));
    other = reader, other.learns = 0;
    CHECK(!n3_outcome_fits(&other));
}

/* The largest inputs, all at once and against the usual, the largest rewards, wishes and words: what it keeps stays within
 * what a snapshot takes, and the sums within int64 (the sanitised build says so). */
static void test_the_worst_it_can_live_stays_within_its_bounds(void)
{
    static uint8_t kept[16384];
    uint32_t seed = 7, t, j;
    memset(start_weights, 127, sizeof start_weights);
    for (j = 0; j < 3; j++) {
        start_bias[j] = j == 1 ? INT32_MAX : INT32_MIN;
    }
    creature(MOST, 3, 3);
    CHECK(n3_outcome_snapshot_bytes(&reader) <= sizeof kept);
    for (t = 0; t < 6000; t++) {
        const int all = (int)(next_random(&seed) % 3u);
        const int32_t felt = next_random(&seed) % 2u ? 255 : -255;
        n3_moment_t moment = {state.input, 0, 0};
        for (j = 0; j < MOST; j++) {
            const int high = all == 0 ? 1 : all == 1 ? 0 : (int)(next_random(&seed) % 2u);
            state.input[j] = (int16_t)(t < 1000 ? 511 : high ? 511 : -511);
        }
        state.decision = (uint8_t)(next_random(&seed) % 3u);
        moment.decision = state.decision;
        lives(next_random(&seed) % 2u ? state.decision : NOTHING, felt, 0);
        (void)n3_outcome_would(&reader, &state, (uint8_t)(next_random(&seed) % 3u), felt > 0 ? N3_OUTCOME_MAX : -N3_OUTCOME_MAX);
        (void)n3_outcome_told(&reader, &state, &moment, (uint8_t)(next_random(&seed) % 3u), N3_OUTCOME_MAX);
        (void)n3_outcome_put(&reader, &outcome, kept);
        CHECK(n3_outcome_valid(&reader, kept) == N3_OK);
    }
    CHECK(judged > 1000);
}

int main(void)
{
    TEST_TAKE(reader_memory, 4096);
    TEST_TAKE(outcome_memory, 4096);
    test_a_class_comes_to_be_worth_all_that_follows_it();
    test_what_is_always_there_is_not_blamed();
    test_a_window_ends_when_it_says();
    test_a_choice_it_holds_is_judged_once_where_it_stood_out_most();
    test_a_choice_it_gave_up_is_not_judged();
    test_a_choice_it_carried_out_is_judged_after_it_chose_again();
    test_what_was_done_in_its_place_is_what_it_learns_of();
    test_a_tick_that_decided_nothing_opens_no_moment();
    test_a_tick_that_decided_nothing_carries_nothing_out();
    test_a_gap_as_long_as_a_window_ends_every_moment();
    test_a_gap_beyond_its_counter_is_a_long_time_not_none();
    test_of_more_choices_than_it_holds_the_oldest_are_still_judged();
    test_what_would_have_come_finds_its_choice_among_more_than_it_holds();
    test_choices_much_closer_than_a_window_still_teach();
    test_more_than_a_moment_is_judged_by_counts_as_the_most();
    test_what_would_have_come_undoes_half_of_a_fear_that_has_become_wrong();
    test_what_would_have_come_is_about_nothing_once_the_window_ended();
    test_a_word_counts_as_much_as_its_source_weighs();
    test_a_word_against_another_counts_for_no_more();
    test_what_it_does_right_needs_no_word();
    test_what_is_felt_wins_over_a_word_that_weighs_less();
    test_the_last_word_holds();
    test_words_about_things_alike_settle_between_them();
    test_only_words_that_go_against_others_are_counted();
    test_wrong_means_the_best_of_the_others();
    test_it_starts_from_its_bundles_readout_and_what_it_feels_corrects_it();
    test_a_reset_is_of_what_was_said_alone();
    test_who_can_learn_so();
    test_the_worst_it_can_live_stays_within_its_bounds();
    return report("test_outcome");
}
