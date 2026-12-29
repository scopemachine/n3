//! A device's loop through n3, as Python's DeviceLoop (arithmetic.md, 16h): device_v1's, device_label_v1's,
//! device_day_v1's, device_pace_v1's and device_act_v1's ticks replayed.
use std::path::PathBuf;

use n3e::{sys, At, Bundle, Device, DeviceRoom, Error, Refusal, Scope, WindowLine};

const INPUTS: [&str; 2] = ["light-window", "light-lamp"];
const OUTPUTS: [&str; 2] = ["night-light", "reading-light"];
const FEEDBACK: [&str; 2] = ["button-1", "button-2"];
const NO_DECISION: u8 = 255;

fn vector(name: &str) -> Vec<u8> {
    set_vector("device_v1", name)
}

fn set_vector(set: &str, name: &str) -> Vec<u8> {
    std::fs::read(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../spec/vectors").join(set).join(name)).unwrap()
}

/// The device bundle at a 4-byte aligned address.
struct Words(Vec<u32>, usize);

impl Words {
    fn bundle() -> Self {
        Self::of("device_v1")
    }

    fn of(set: &str) -> Self {
        Self::from(set_vector(set, "device.n3b"))
    }

    fn from(bytes: Vec<u8>) -> Self {
        let mut words = vec![0u32; bytes.len().div_ceil(4)];
        unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), words.as_mut_ptr().cast::<u8>(), bytes.len()) };
        Words(words, bytes.len())
    }

    fn get(&self) -> Bundle<'_> {
        Bundle::new(unsafe { std::slice::from_raw_parts(self.0.as_ptr().cast::<u8>(), self.1) }).unwrap()
    }
}

/// A room on the heap, never through the stack: a test thread's is small.
fn zeroed<T>() -> Box<T> {
    // SAFETY: DeviceRoom is plain C data whose all-zero value is valid, as its `new` says.
    unsafe { Box::new_zeroed().assume_init() }
}

/// The block the bundle needs, as the runtime says: a Vec of u64 is aligned to 8.
fn block_for(bundle: &Words) -> Vec<u64> {
    vec![0; Device::needs(bundle.get()).unwrap().div_ceil(8)]
}

fn readings() -> Vec<[i32; 2]> {
    readings_of("device_v1")
}

fn readings_of(set: &str) -> Vec<[i32; 2]> {
    let values: Vec<i32> =
        set_vector(set, "readings.bin").as_chunks::<4>().0.iter().map(|&b| i32::from_le_bytes(b)).collect();
    values.as_chunks::<2>().0.to_vec()
}

#[test]
fn every_tick_decides_and_acts_as_the_vectors() {
    let bundle = Words::bundle();
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let inputs = INPUTS.map(|name| device.input(name).unwrap());
    let outputs = OUTPUTS.map(|name| device.output(name).unwrap());
    let feedback = FEEDBACK.map(|name| device.feedback(name).unwrap());
    let (presses, decisions) = (vector("presses.bin"), vector("decisions.bin"));
    let acted: Vec<i32> = vector("acted.bin").as_chunks::<4>().0.iter().map(|&b| i32::from_le_bytes(b)).collect();
    for (t, reading) in readings().iter().enumerate() {
        for (input, value) in inputs.iter().zip(reading) {
            device.set(*input, *value);
        }
        for (k, source) in feedback.iter().enumerate() {
            if presses[2 * t + k] != 0 {
                device.press(*source).unwrap();
            }
        }
        let tick = device.tick().unwrap();
        for (k, output) in outputs.iter().enumerate() {
            let want = |v: u8| (v != NO_DECISION).then_some(v);
            assert_eq!(tick.decision(*output), want(decisions[2 * t + k]), "tick {t}, {}", OUTPUTS[k]);
            let acted = (acted[2 * t + k] != i32::MIN).then_some(acted[2 * t + k]);
            assert_eq!(tick.value(*output), acted, "tick {t}, {}", OUTPUTS[k]);
        }
    }
}

/// The whole report of a tick (arithmetic.md, 16h), on device_v1: what each view and reader did and sent, what the
/// device sent in all, the readings it took and what its sources took.
#[test]
fn a_tick_tells_what_each_part_did_and_what_the_device_sent_as_the_vectors() {
    const VIEW_BYTES: usize = 32;
    const READER_BYTES: usize = 20;
    const BEAT_BYTES: usize = 140;
    let bundle = Words::bundle();
    let (mut room, mut block) = (zeroed::<DeviceRoom>(), block_for(&bundle));
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let inputs = INPUTS.map(|name| device.input(name).unwrap());
    let sources = FEEDBACK.map(|name| device.feedback(name).unwrap());
    let (presses, views, readers) = (vector("presses.bin"), vector("views.bin"), vector("readers.bin"));
    let (beats, taken) = (vector("heartbeat.bin"), vector("taken.bin"));
    let taken: Vec<u16> = taken.as_chunks::<2>().0.iter().map(|&b| u16::from_le_bytes(b)).collect();
    let (mut messages, mut heartbeats) = (0, 0);
    for (t, reading) in readings().iter().enumerate() {
        for k in 0..2 {
            device.set(inputs[k], reading[k]);
            if presses[2 * t + k] != 0 {
                device.press(sources[k]).unwrap();
            }
        }
        let tick = device.tick().unwrap();
        assert_eq!(inputs.map(|input| tick.reading(input)), *reading, "tick {t}");

        let mut sent: Vec<&[u8]> = Vec::new();
        let (mut packed_views, mut packed_readers) = (Vec::new(), Vec::new());
        for part in tick.views() {
            let did = part.did.unwrap();
            packed_views.extend([did.sent, did.valid, did.fired, 0]);
            packed_views
                .extend([did.novelty, did.peer_deviation, did.cross_distance].iter().flat_map(|v| v.to_le_bytes()));
            packed_views.extend(did.card);
            assert_eq!(part.message.is_some(), did.sent != 0, "tick {t}, view {}", part.sender);
            sent.extend(part.message.inspect(|message| assert_eq!(sender_of(message), part.sender)));
        }
        for part in tick.readers() {
            let did = part.did.unwrap();
            packed_readers.extend([did.decision, did.role, did.used, did.sent]);
            packed_readers.extend(did.card);
            assert_eq!(part.message.is_some(), did.sent != 0, "tick {t}, reader {}", part.sender);
            sent.extend(part.message.inspect(|message| assert_eq!(sender_of(message), part.sender)));
        }
        assert_eq!(packed_views, views[4 * VIEW_BYTES * t..][..4 * VIEW_BYTES], "tick {t}");
        assert_eq!(packed_readers, readers[2 * READER_BYTES * t..][..2 * READER_BYTES], "tick {t}");
        messages += sent.len();

        let beat = &beats[BEAT_BYTES * t..][..BEAT_BYTES];
        let beat = &beat[1..][..beat[0] as usize];
        assert_eq!(tick.heartbeat().collect::<Vec<_>>().concat(), beat, "tick {t}");
        heartbeats += tick.heartbeat().count();
        sent.extend(tick.heartbeat());
        assert_eq!(
            tick.frames().collect::<Vec<_>>(),
            sent,
            "tick {t}: the frames are the views', the readers', the heartbeat's"
        );

        let bits = |k: usize, of: &dyn Fn(usize) -> bool| {
            assert_eq!((0..2).map(|s| u16::from(of(s)) << s).sum::<u16>(), taken[8 * t + k], "tick {t}, column {k}");
        };
        bits(0, &|s| tick.pressed(sources[s]));
        bits(1, &|s| tick.learnt(sources[s]));
        bits(2, &|s| tick.reset(sources[s]));
        bits(3, &|s| tick.forgot(sources[s]));
    }
    assert!(messages > 1000 && heartbeats > 10, "{messages} messages, {heartbeats} heartbeats");
}

/// The part a radio message is of, the message whole by the runtime's own check (protocol.md).
fn sender_of(message: &[u8]) -> u8 {
    // SAFETY: plain C data whose all-zero value is valid; the message is read within its length.
    unsafe {
        let mut header: sys::n3_header_t = std::mem::zeroed();
        assert_eq!(sys::n3_message_check(message.as_ptr(), message.len(), &mut header), sys::N3_OK);
        header.sender_id
    }
}

/// arithmetic.md, 16e and 16h: a reset keeps what was taught, at a day's weight. It is taken once, at the next tick, and
/// what the output says at once is unchanged, while a forget takes the reader back to how it was born.
#[test]
fn a_reset_keeps_what_was_taught_and_a_forget_does_not() {
    #[derive(Clone, Copy, PartialEq)]
    enum Then {
        Nothing,
        Reset,
        Forget,
    }
    let taught = |then: Then| {
        let bundle = Words::bundle();
        let (mut room, mut block) = (zeroed::<DeviceRoom>(), block_for(&bundle));
        let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
        let inputs = INPUTS.map(|name| device.input(name).unwrap());
        let (output, button) = (device.output(OUTPUTS[0]).unwrap(), device.feedback(FEEDBACK[0]).unwrap());
        assert_eq!(device.reset(button, 0), Err(Error::Argument));
        for (t, reading) in readings()[..400].iter().enumerate() {
            (0..2).for_each(|k| device.set(inputs[k], reading[k]));
            if t % 7 == 0 {
                device.press(button).unwrap();
            }
            device.tick().unwrap();
        }
        match then {
            Then::Nothing => {}
            Then::Reset => device.reset(button, 3).unwrap(),
            Then::Forget => device.forget(button).unwrap(),
        }
        let tick = device.tick().unwrap();
        assert_eq!((tick.reset(button), tick.forgot(button)), (then == Then::Reset, then == Then::Forget));
        let decided = tick.decision(output);
        let again = device.tick().unwrap();
        assert!(!again.reset(button) && !again.forgot(button));
        let mut kept = vec![0u8; device.snapshot_len(Scope::Copy).unwrap()];
        device.snapshot(Scope::Copy, &mut kept).unwrap();
        (decided, kept)
    };
    let (as_taught, reset, forgotten) = (taught(Then::Nothing), taught(Then::Reset), taught(Then::Forget));
    assert_eq!(reset.0, as_taught.0);
    assert!(reset.1 != as_taught.1 && reset.1 != forgotten.1);
}

/// arithmetic.md, 16h and 16i, "Where a refusal stopped": what was checked when a bundle or a snapshot was refused.
#[test]
fn a_refusal_says_what_was_checked() {
    let bundle = Words::bundle();
    let (mut room, mut block) = (zeroed::<DeviceRoom>(), block_for(&bundle));

    let mut headless = vector("device.n3b");
    headless[0] ^= 1;
    let headless = Words::from(headless);
    let refused = Device::needs(headless.get()).unwrap_err();
    assert_eq!((refused.error, refused.at, refused.part), (Error::Bundle, At::Head, None));
    let refused = Device::open(&mut block, headless.get(), &mut room).err().unwrap();
    assert_eq!((refused.error, refused.at), (Error::Bundle, At::Head));

    let short = block.len() - 1;
    let refused = Device::open(&mut block[..short], bundle.get(), &mut room).err().unwrap();
    assert_eq!(refused, Refusal { error: Error::Buffer, at: At::Call, part: None, offset: 0 });

    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let mut snapshot = vec![0u8; device.snapshot_len(Scope::Copy).unwrap()];
    device.snapshot(Scope::Copy, &mut snapshot).unwrap();
    let last = snapshot.len() - 1;
    snapshot[last] ^= 1;
    let refused = device.load(&snapshot).unwrap_err();
    assert_eq!((refused.error, refused.at), (Error::Bundle, At::Seal));
    assert!(refused.to_string().contains("did not arrive whole"), "{refused}");

    let other = Words::of("device_label_v1");
    let (mut other_room, mut other_block) = (zeroed::<DeviceRoom>(), block_for(&other));
    let unit = Device::open(&mut other_block, other.get(), &mut other_room).unwrap();
    let mut foreign = vec![0u8; unit.snapshot_len(Scope::Copy).unwrap()];
    unit.snapshot(Scope::Copy, &mut foreign).unwrap();
    assert_eq!(device.load(&foreign).unwrap_err().at, At::Fingerprint);
}

/// What has no safe wrapper is called through `n3e::sys` on the same device: health's report of each night (16g), as
/// device_v1 records it.
#[test]
fn a_call_without_a_wrapper_reaches_the_device_by_its_pointer() {
    const FIELDS: usize = 6;
    let bundle = Words::bundle();
    let (mut room, mut block) = (zeroed::<DeviceRoom>(), block_for(&bundle));
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let inputs = INPUTS.map(|name| device.input(name).unwrap());
    let sources = FEEDBACK.map(|name| device.feedback(name).unwrap());
    let (presses, nights) = (vector("presses.bin"), vector("nights.bin"));
    let nights: Vec<i32> = nights.as_chunks::<4>().0.iter().map(|&b| i32::from_le_bytes(b)).collect();
    let known = |worth: i32| if worth == sys::N3_HEALTH_NONE { -1 } else { worth };
    let mut worths = Vec::new();
    for (t, reading) in readings().iter().enumerate() {
        for k in 0..2 {
            device.set(inputs[k], reading[k]);
            if presses[2 * t + k] != 0 {
                device.press(sources[k]).unwrap();
            }
        }
        if device.tick().unwrap().night() {
            // SAFETY: plain C data whose all-zero value is valid.
            let mut health: sys::n3_health_report_t = unsafe { std::mem::zeroed() };
            // SAFETY: an open device and a report to write; its lines stand until the next tick.
            let lines = unsafe {
                assert_eq!(sys::n3_device_health(device.as_ptr(), &mut health), sys::N3_OK);
                std::slice::from_raw_parts(health.views, health.n_views as usize)
            };
            worths.extend(lines.iter().map(|line| known(line.worth)));
        }
    }
    assert_eq!(worths, nights.chunks(FIELDS).map(|line| line[0]).collect::<Vec<_>>());
    assert_eq!(worths.len(), 3 * 4);
}

/// device_day_v1 (arithmetic.md 16g, "Within the day"): every window that closes, what it named and muted.
#[test]
fn a_day_mute_closes_its_windows_as_the_vectors() {
    let bundle = Words::of("device_day_v1");
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let inputs = INPUTS.map(|name| device.input(name).unwrap());
    let feedback = FEEDBACK.map(|name| device.feedback(name).unwrap());
    let presses = set_vector("device_day_v1", "presses.bin");
    let want: Vec<(usize, [u8; 2])> = set_vector("device_day_v1", "windows.bin")
        .as_chunks::<6>()
        .0
        .iter()
        .map(|row| (u32::from_le_bytes([row[0], row[1], row[2], row[3]]) as usize, [row[4], row[5]]))
        .collect();
    let mut got = Vec::new();
    for (t, reading) in readings_of("device_day_v1").iter().enumerate() {
        for (input, value) in inputs.iter().zip(reading) {
            device.set(*input, *value);
        }
        for (k, source) in feedback.iter().enumerate() {
            if presses[2 * t + k] != 0 {
                device.press(*source).unwrap();
            }
        }
        if let Some(lines) = device.tick().unwrap().window() {
            let flags = |line: &WindowLine| u8::from(line.named) | (u8::from(line.muted) << 1);
            got.push((t, [flags(&lines[0]), flags(&lines[1])]));
        }
    }
    assert!(want.iter().any(|(_, flags)| flags[1] & 2 != 0), "the set mutes the lamp within the day");
    assert_eq!(got, want);
}

/// device_pace_v1 (arithmetic.md, 16j): the lamp's sensor, looked at on one tick in two, is given a reading only then.
#[test]
fn a_slower_sensor_is_asked_only_when_it_has_something_new() {
    const SET: &str = "device_pace_v1";
    let bundle = Words::of(SET);
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let inputs = INPUTS.map(|name| device.input(name).unwrap());
    let outputs = OUTPUTS.map(|name| device.output(name).unwrap());
    let feedback = FEEDBACK.map(|name| device.feedback(name).unwrap());
    let (presses, decisions) = (set_vector(SET, "presses.bin"), set_vector(SET, "decisions.bin"));
    let skipped: Vec<u32> =
        set_vector(SET, "skipped.bin").as_chunks::<4>().0.iter().map(|&b| u32::from_le_bytes(b)).collect();
    let mut asked = [0; 2];
    for (t, reading) in readings_of(SET).iter().enumerate() {
        if skipped[t] != 0 {
            device.missed(skipped[t]).unwrap();
        }
        for (k, input) in inputs.iter().enumerate() {
            let reads = device.will_read(*input).unwrap();
            asked[k] += usize::from(reads);
            device.set(*input, if reads { reading[k] } else { -1 }); // nobody looks at that one
        }
        for (k, source) in feedback.iter().enumerate() {
            if presses[2 * t + k] != 0 {
                device.press(*source).unwrap();
            }
        }
        let tick = device.tick().unwrap();
        for (k, output) in outputs.iter().enumerate() {
            let want = decisions[2 * t + k];
            assert_eq!(tick.decision(*output), (want != NO_DECISION).then_some(want), "tick {t}, {}", OUTPUTS[k]);
        }
    }
    let ticks = readings_of(SET).len();
    assert!(asked[0] == ticks && asked[1].abs_diff(ticks / 2) <= 5, "{asked:?} of {ticks} ticks");
}

#[test]
fn a_press_is_reported_on_the_next_tick() {
    let bundle = Words::bundle();
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    for name in INPUTS {
        device.input(name).unwrap();
    }
    let button = device.feedback("button-2").unwrap();
    assert!(!device.tick().unwrap().pressed(button));
    device.press(button).unwrap();
    assert!(device.tick().unwrap().pressed(button));
    assert!(!device.tick().unwrap().pressed(button));
}

#[test]
fn names_the_device_does_not_have_are_missing() {
    let bundle = Words::bundle();
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    assert_eq!(device.input("light-door").err(), Some(Error::Missing));
    assert_eq!(device.input("night-light").err(), Some(Error::Missing));
    assert_eq!(device.output("light-lamp").err(), Some(Error::Missing));
    assert_eq!(device.feedback("button-3").err(), Some(Error::Missing));
    assert_eq!(device.input("light-window\0").err(), Some(Error::Missing));
    assert_eq!(device.input(&"x".repeat(40)).err(), Some(Error::Missing));
}

#[test]
fn a_device_ignores_what_it_hosts_and_refuses_a_broken_message() {
    let bundle = Words::bundle();
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let own_view_codes = [2u8, 1, 0, 0, 0, 1, 0, 0, 1, 1, 0x30];
    assert_eq!(device.hear(&own_view_codes), Ok(false));
    assert_eq!(device.hear(&own_view_codes[..5]), Err(Error::Message));
    assert_eq!(device.hear(&[0u8; 251]), Err(Error::Message));
}

#[test]
fn a_tick_waits_for_every_input_to_be_wired() {
    let bundle = Words::bundle();
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    device.input("light-lamp").unwrap();
    assert_eq!(device.tick().err(), Some(Error::State));
    device.input("light-window").unwrap();
    assert!(device.tick().is_ok());
}

#[test]
fn a_device_ticks_at_its_bundles_pace() {
    let bundle = Words::bundle();
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    assert_eq!(device.tick_us(), 100_000);
}

#[test]
fn a_room_opens_again_with_nothing_wired() {
    let bundle = Words::bundle();
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    {
        let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
        for name in INPUTS {
            device.input(name).unwrap();
        }
        device.tick().unwrap();
    }
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    assert_eq!(device.tick().err(), Some(Error::State));
}

#[test]
fn presses_that_name_their_class_decide_as_the_vectors() {
    const SOURCES: [&str; 5] = ["button-dark", "button-dim", "button-bright", "button-1", "button-on"];
    let bundle = Words::of("device_label_v1");
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let inputs = INPUTS.map(|name| device.input(name).unwrap());
    let outputs = ["scene", "night-light"].map(|name| device.output(name).unwrap());
    let sources = SOURCES.map(|name| device.feedback(name).unwrap());
    let set = |name| set_vector("device_label_v1", name);
    let (presses, decisions) = (set("presses.bin"), set("decisions.bin"));
    for (t, reading) in readings_of("device_label_v1").iter().enumerate() {
        for (input, value) in inputs.iter().zip(reading) {
            device.set(*input, *value);
        }
        for (k, source) in sources.iter().enumerate() {
            if presses[SOURCES.len() * t + k] != 0 {
                device.press(*source).unwrap();
            }
        }
        let tick = device.tick().unwrap();
        for (k, output) in outputs.iter().enumerate() {
            let want = decisions[2 * t + k];
            assert_eq!(tick.decision(*output), (want != NO_DECISION).then_some(want), "tick {t}, output {k}");
        }
    }
}

/// arithmetic.md, 16n: device_outcome_v1 as far as its first restart, a lamp that learns from what is felt after what it did.
#[test]
fn an_output_that_decides_learns_from_what_is_felt_as_the_vectors() {
    let set = |name| set_vector("device_outcome_v1", name);
    let whole = |name| set(name).as_chunks::<4>().0.iter().map(|b| i32::from_le_bytes(*b)).collect::<Vec<_>>();
    let (readings, felt, would) = (whole("readings.bin"), whole("felt.bin"), whole("would.bin"));
    let (presses, done, decisions) = (set("presses.bin"), set("done.bin"), set("decisions.bin"));
    let (skipped, restarts) = (whole("skipped.bin"), set("restarts.bin"));
    let bundle = Words::of("device_outcome_v1");
    let (mut room, mut block) = (zeroed::<DeviceRoom>(), block_for(&bundle));
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let (light, lamp) = (device.input("light-window").unwrap(), device.output("lamp").unwrap());
    let buttons = ["button-off", "button-full"].map(|name| device.feedback(name).unwrap());
    let comfort = device.reward_index("comfort").unwrap();
    let mut judged = 0;
    for t in 0..restarts.iter().position(|&r| r != 0).unwrap() {
        device.set(light, readings[t]);
        if skipped[t] != 0 {
            device.missed(skipped[t] as u32).unwrap();
        }
        for (k, button) in buttons.iter().enumerate().filter(|(k, _)| presses[2 * t + k] != 0) {
            device.press(*button).unwrap_or_else(|e| panic!("button {k}: {e:?}"));
        }
        if done[t] != 0 {
            device.done(lamp, (done[t] != NO_DECISION).then(|| done[t] - 1)).unwrap();
        }
        if would[2 * t] != 0 {
            device.would(lamp, would[2 * t] as u8 - 1, would[2 * t + 1]).unwrap();
        }
        device.reward(comfort, felt[t]).unwrap();
        let tick = device.tick().unwrap();
        assert_eq!(tick.decision(lamp), (decisions[t] != NO_DECISION).then_some(decisions[t]), "tick {t}");
        judged += usize::from(tick.judged(lamp));
    }
    assert!(judged > 100);
    assert_eq!(device.done(lamp, Some(3)), Err(Error::Argument));
    assert_eq!(device.would(lamp, 0, 1024), Err(Error::Argument));
}

/// arithmetic.md 16i, "A snapshot" (decision 69): what one unit learnt, taken whole by another of its bundle.
#[test]
fn a_snapshot_carries_what_one_unit_learnt_to_another() {
    let bundle = Words::bundle();
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut taught = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let inputs = INPUTS.map(|name| taught.input(name).unwrap());
    let button = taught.feedback(FEEDBACK[0]).unwrap();
    for reading in readings().iter().take(60) {
        for (input, value) in inputs.iter().zip(reading) {
            taught.set(*input, *value);
        }
        taught.press(button).unwrap();
        taught.tick().unwrap();
    }
    let len = taught.snapshot_len(Scope::Copy).unwrap();
    let mut snapshot = vec![0u8; len];
    assert_eq!(taught.snapshot(Scope::Copy, &mut snapshot[..len - 1]), Err(Error::Argument));
    assert_eq!(taught.snapshot(Scope::Copy, &mut snapshot), Ok(len));
    assert!(taught.snapshot_len(Scope::Local).unwrap() > len);

    let mut other_room = zeroed::<DeviceRoom>();
    let mut other_block = block_for(&bundle);
    let mut unit = Device::open(&mut other_block, bundle.get(), &mut other_room).unwrap();
    let mut damaged = snapshot.clone();
    damaged[30] ^= 1;
    assert_eq!(unit.load(&damaged).map_err(Error::from), Err(Error::Bundle));
    assert_eq!(unit.load(&snapshot[..len - 1]).map_err(Error::from), Err(Error::Bundle));
    unit.load(&snapshot).unwrap();
    let mut again = vec![0u8; unit.snapshot_len(Scope::Copy).unwrap()];
    assert_eq!(unit.snapshot(Scope::Copy, &mut again), Ok(len));
    assert_eq!(again, snapshot);
}

/// device_act_v1 (arithmetic.md 16h, 16i and 16l): an output that acts, taught and corrected, through a restart on its
/// own local snapshot and a copy on another unit.
#[test]
fn an_output_that_acts_replays_the_vectors_through_a_restart_and_a_copy() {
    const SET: &str = "device_act_v1";
    const SOURCES: [&str; 3] = ["hand", "line", "button-1"];
    const ACT_OUTPUTS: [&str; 2] = ["steer", "night-light"];
    const TAUGHT: u8 = 1;
    const REFERENCE: u8 = 2;
    const COPY: u8 = 2;
    let set = |name| set_vector(SET, name);
    let words = |name| -> Vec<i32> { set(name).as_chunks::<4>().0.iter().map(|&b| i32::from_le_bytes(b)).collect() };
    let (presses, values, calls) = (set("presses.bin"), words("values.bin"), set("calls.bin"));
    let (saves, restarts) = (set("saves.bin"), set("restarts.bin"));
    let (decisions, acted, acting) = (set("decisions.bin"), words("acted.bin"), set("acting.bin"));
    let taken: Vec<u16> = set("taken.bin").as_chunks::<2>().0.iter().map(|&b| u16::from_le_bytes(b)).collect();
    let (want_local, want_copy) = (set("local.bin"), set("copy.bin"));
    let bundle = Words::of(SET);
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let (mut local, mut copy) = (Vec::new(), Vec::new());
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let mut saved = 0;
    for (t, reading) in readings_of(SET).iter().enumerate() {
        if saves[t] != 0 {
            local = vec![0u8; device.snapshot_len(Scope::Local).unwrap()];
            copy = vec![0u8; device.snapshot_len(Scope::Copy).unwrap()];
            device.snapshot(Scope::Local, &mut local).unwrap();
            device.snapshot(Scope::Copy, &mut copy).unwrap();
            assert_eq!(local, want_local[saved * local.len()..][..local.len()], "local before tick {t}");
            assert_eq!(copy, want_copy[saved * copy.len()..][..copy.len()], "copy before tick {t}");
            saved += 1;
        }
        if restarts[t] != 0 {
            if restarts[t] == COPY {
                room = zeroed::<DeviceRoom>(); /* another unit */
            }
            device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
            device.load(if restarts[t] == COPY { &copy } else { &local }).unwrap();
        }
        let inputs = ["light-left", "light-right"].map(|name| device.input(name).unwrap());
        let outputs = ACT_OUTPUTS.map(|name| device.output(name).unwrap());
        let sources = SOURCES.map(|name| device.feedback(name).unwrap());
        for (input, value) in inputs.iter().zip(reading) {
            device.set(*input, *value);
        }
        let given = |k: usize| (presses[3 * t + k] != 0).then_some(values[3 * t + k]);
        if let Some(value) = given(0) {
            device.target(sources[0], value).unwrap();
        }
        if let Some(side) = given(1) {
            device.side(sources[1], side).unwrap();
        }
        if given(2).is_some() {
            device.press(sources[2]).unwrap();
        }
        if calls[2 * t] & TAUGHT != 0 {
            device.taught(ACT_OUTPUTS[0]).unwrap();
        }
        if calls[2 * t] & REFERENCE != 0 {
            device.reference(ACT_OUTPUTS[0]).unwrap();
        }
        let tick = device.tick().unwrap();
        let steer = tick.acting(outputs[0]).unwrap();
        let report = &acting[16 * t..][..8];
        assert_eq!(steer.value, i32::from_le_bytes(report[..4].try_into().unwrap()), "tick {t}");
        assert_eq!((steer.phase, steer.gate_open as u8, steer.usable as u8), (report[4], report[5], report[6]));
        assert_eq!(tick.acting(outputs[1]), None);
        assert_eq!(tick.value(outputs[0]), Some(acted[2 * t]), "tick {t}");
        let light = acted[2 * t + 1];
        assert_eq!(tick.value(outputs[1]), (light != i32::MIN).then_some(light), "tick {t}");
        let want = decisions[2 * t + 1];
        assert_eq!(tick.decision(outputs[1]), (want != NO_DECISION).then_some(want), "tick {t}");
        let bits = |k: usize| (0..3).filter(|&s| taken[8 * t + k] >> s & 1 != 0).collect::<Vec<_>>();
        assert_eq!((0..3).filter(|&s| tick.pressed(sources[s])).collect::<Vec<_>>(), bits(0), "tick {t}");
        assert_eq!((0..3).filter(|&s| tick.target_taken(sources[s])).collect::<Vec<_>>(), bits(4), "tick {t}");
        assert_eq!((0..3).filter(|&s| tick.side_taken(sources[s])).collect::<Vec<_>>(), bits(5), "tick {t}");
        assert_eq!(tick.taught(outputs[0]), taken[8 * t + 6] & 1 != 0, "tick {t}");
        assert_eq!(tick.referenced(outputs[0]), taken[8 * t + 7] & 1 != 0, "tick {t}");
    }
    assert_eq!(saved, 3);
}

#[test]
fn feedback_of_another_kind_and_taught_on_an_output_that_decides_are_refused() {
    let bundle = Words::of("device_act_v1");
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let (hand, line, button) =
        (device.feedback("hand").unwrap(), device.feedback("line").unwrap(), device.feedback("button-1").unwrap());
    assert_eq!(device.target(button, 1), Err(Error::Argument));
    assert_eq!(device.target(hand, 1001), Err(Error::Argument));
    assert_eq!(device.side(hand, 1), Err(Error::Argument));
    assert_eq!(device.side(line, 0), Err(Error::Argument));
    assert_eq!(device.press(hand), Err(Error::Argument));
    assert_eq!(device.taught("night-light"), Err(Error::Argument));
    assert_eq!(device.taught("tail"), Err(Error::Missing));
    assert_eq!(device.reference("tail"), Err(Error::Missing));
    assert_eq!(device.load(&[0u8; 8]).map_err(Error::from), Err(Error::Bundle));
    let mut short = [0u8; 4];
    for scope in [Scope::Copy, Scope::Local] {
        assert_eq!(device.snapshot(scope, &mut short), Err(Error::Argument));
    }
}

/// device_act_v1's bundle with a reward of its first output, `bumper`, which reads nothing, judged by n³'s own critic
/// from its first ticks on (bundle.md, 19: a horizon of 2 ticks, its act changes no reading).
fn with_a_bumper() -> Words {
    let name = |text: &str| [text.as_bytes(), &vec![0; 32 - text.len()]].concat();
    let mut bytes = set_vector("device_act_v1", "device.n3b");
    let rewards = [
        vec![1, 0, 0, 0],
        name("bumper"),
        name("reward"),
        vec![1, 0, 0, 0, 1, 0, 0, 0, 8, 0, 0, 0],
        name("near"),
        vec![1, 1, 0, 0, 0, 0, 0, 0],
    ]
    .concat();
    bytes.extend([18, 0, 0, 0]);
    bytes.extend((rewards.len() as u32).to_le_bytes());
    bytes.extend(rewards);
    bytes[6] += 1; // the sections it holds
    Words::from(bytes)
}

/// arithmetic.md, 16h: hurt by what lay where a higher value goes, the output goes lower; and the other way round.
#[test]
fn a_hurt_turns_an_output_away_from_what_it_did() {
    let turned = |toward: i32| {
        let bundle = with_a_bumper();
        let (mut room, mut block) = (zeroed::<DeviceRoom>(), block_for(&bundle));
        let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
        for name in ["light-left", "light-right"] {
            let input = device.input(name).unwrap();
            device.set(input, 60);
        }
        let (steer, hand) = (device.output("steer").unwrap(), device.feedback("hand").unwrap());
        let (near, bumper) = (device.act_index("near").unwrap(), device.reward_index("bumper").unwrap());
        for _ in 0..80 {
            device.target(hand, 10).unwrap();
            assert!(!device.tick().unwrap().judged(steer));
        }
        device.taught("steer").unwrap();
        let before = (0..10).map(|_| device.tick().unwrap().value(steer).unwrap()).last().unwrap();
        device.did(near, toward).unwrap();
        device.reward(bumper, -100).unwrap();
        let tick = device.tick().unwrap();
        assert!(tick.judged(steer));
        tick.value(steer).unwrap() - before
    };
    assert!(turned(1) < 0 && turned(-1) > 0);
}

#[test]
fn an_act_or_a_reward_the_device_does_not_have_is_missing_and_a_value_beyond_is_refused() {
    let bundle = with_a_bumper();
    let (mut room, mut block) = (zeroed::<DeviceRoom>(), block_for(&bundle));
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    assert_eq!(device.act_index("bumper"), Err(Error::Missing));
    assert_eq!(device.reward_index("near"), Err(Error::Missing));
    let (near, bumper) = (device.act_index("near").unwrap(), device.reward_index("bumper").unwrap());
    assert_eq!(device.did(near, 2), Err(Error::Argument));
    assert_eq!(device.reward(bumper, -256), Err(Error::Argument));
}

/// device_frame_v1 (arithmetic.md, 16h; decision 71): one frame input read by two views, one reading input read by
/// one view, a reader that decides, every tick replayed through the Rust binding.
#[test]
fn a_frame_wired_and_a_tick_run_on_the_new_vector_set() {
    const SET: &str = "device_frame_v1";
    const SET_INPUTS: [&str; 2] = ["camera", "light"];
    const FRAME_BYTES: usize = 8 * 8 * 3;
    let set = |name| set_vector(SET, name);
    let words = |name| -> Vec<i32> { set(name).as_chunks::<4>().0.iter().map(|&b| i32::from_le_bytes(b)).collect() };
    let (presses, decisions) = (set("presses.bin"), set("decisions.bin"));
    let acted: Vec<i32> = words("acted.bin");
    let (readings, frames) = (words("readings.bin"), set("frames.bin"));
    let bundle = Words::of(SET);
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let mut nothing = [|_: &mut [u8]| {}; 2];
    let [one, other] = &mut nothing;
    assert_eq!(device.frame(SET_INPUTS[1], one).err(), Some(Error::Argument));
    assert_eq!(device.input(SET_INPUTS[0]).err(), Some(Error::Argument));
    assert_eq!(device.frame("sound", other).err(), Some(Error::Missing));
    let tick = std::cell::Cell::new(0usize);
    let mut fill = |out: &mut [u8]| {
        let t = tick.get();
        out.copy_from_slice(&frames[t * FRAME_BYTES..][..FRAME_BYTES]);
    };
    let camera = device.frame(SET_INPUTS[0], &mut fill).unwrap();
    assert_eq!(device.input_shape(camera).unwrap(), (1, [8, 8, 3]));
    let light = device.input(SET_INPUTS[1]).unwrap();
    assert_eq!(device.input_shape(light).unwrap(), (0, [1, 1, 1]));
    let output = device.output("scene").unwrap();
    let button = device.feedback("button-1").unwrap();
    for t in 0..ticks_of(SET) {
        tick.set(t);
        device.set(light, readings[2 * t + 1]);
        if presses[t] != 0 {
            device.press(button).unwrap();
        }
        let tick_out = device.tick().unwrap();
        let want = decisions[t];
        assert_eq!(tick_out.decision(output), (want != NO_DECISION).then_some(want), "tick {t}");
        let acted = acted[t];
        assert_eq!(tick_out.value(output), (acted != i32::MIN).then_some(acted), "tick {t}");
    }
}

/// device_large_v1 (arithmetic.md, 11 and 16h; decision 93): a view of 512 units, which no radio frame carries, read by
/// its device's reader from memory: every decision, before and after what it learns from the presses.
#[test]
fn a_view_no_radio_frame_carries_is_read_from_the_devices_memory() {
    const SET: &str = "device_large_v1";
    const FRAME_BYTES: usize = 8 * 16;
    let set = |name| set_vector(SET, name);
    let readings: Vec<i32> = set("readings.bin").as_chunks::<4>().0.iter().map(|&b| i32::from_le_bytes(b)).collect();
    let (presses, decisions, frames) = (set("presses.bin"), set("decisions.bin"), set("frames.bin"));
    let bundle = Words::of(SET);
    let mut room = zeroed::<DeviceRoom>();
    let mut block = block_for(&bundle);
    let mut device = Device::open(&mut block, bundle.get(), &mut room).unwrap();
    let tick = std::cell::Cell::new(0usize);
    let mut fill = |out: &mut [u8]| out.copy_from_slice(&frames[tick.get() * FRAME_BYTES..][..FRAME_BYTES]);
    device.frame("camera", &mut fill).unwrap();
    let light = device.input("light").unwrap();
    let output = device.output("side").unwrap();
    let button = device.feedback("button-1").unwrap();
    for t in 0..ticks_of(SET) {
        tick.set(t);
        device.set(light, readings[2 * t + 1]);
        if presses[t] != 0 {
            device.press(button).unwrap();
        }
        let tick_out = device.tick().unwrap();
        assert_eq!(tick_out.decision(output), Some(decisions[t]), "tick {t}");
    }
}

fn ticks_of(set: &str) -> usize {
    set_vector(set, "decisions.bin").len()
}

#[test]
fn a_block_of_whole_words_holds_any_number_of_bytes() {
    assert_eq!(n3e::block_words(0), 0);
    assert_eq!(n3e::block_words(1), 1);
    assert_eq!(n3e::block_words(8), 1);
    assert_eq!(n3e::block_words(65_537), 8193);
    let _: usize = n3e::DEVICE_BYTES; // the project's devices.bytes (N3_PROJECT, N3_DEVICE), 0 when none is named
}
