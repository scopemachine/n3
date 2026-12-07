//! A device's loop through n3, as Python's DeviceLoop (arithmetic.md, 16h): device_v1's ticks replayed.
use std::path::PathBuf;

use n3::{Bundle, Device, DeviceRoom, Error, Kept, Plugins};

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
        let bytes = set_vector(set, "device.n3b");
        let mut words = vec![0u32; bytes.len().div_ceil(4)];
        unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), words.as_mut_ptr().cast::<u8>(), bytes.len()) };
        Words(words, bytes.len())
    }

    fn get(&self) -> Bundle<'_> {
        Bundle::new(unsafe { std::slice::from_raw_parts(self.0.as_ptr().cast::<u8>(), self.1) }).unwrap()
    }
}

/// A room or kept bytes on the heap, never through the stack: at a large header's limits they pass a test thread's.
fn zeroed<T>() -> Box<T> {
    // SAFETY: DeviceRoom and Kept are plain C data whose all-zero value is valid, as their `new` says.
    unsafe { Box::new_zeroed().assume_init() }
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
    let (mut room, mut kept) = (zeroed::<DeviceRoom>(), zeroed::<Kept>());
    let mut device = Device::open(bundle.get(), Plugins::standard(), &mut room, Some(&mut kept)).unwrap();
    let inputs = INPUTS.map(|name| device.input(name).unwrap());
    let outputs = OUTPUTS.map(|name| device.output(name).unwrap());
    let feedback = FEEDBACK.map(|name| device.feedback(name).unwrap());
    let (presses, decisions, acted) = (vector("presses.bin"), vector("decisions.bin"), vector("acted.bin"));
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
            assert_eq!(tick.acted(*output), want(acted[2 * t + k]), "tick {t}, {}", OUTPUTS[k]);
        }
    }
}

#[test]
fn a_press_is_reported_on_the_next_tick() {
    let bundle = Words::bundle();
    let (mut room, mut kept) = (zeroed::<DeviceRoom>(), zeroed::<Kept>());
    let mut device = Device::open(bundle.get(), Plugins::standard(), &mut room, Some(&mut kept)).unwrap();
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
    let (mut room, mut kept) = (zeroed::<DeviceRoom>(), zeroed::<Kept>());
    let mut device = Device::open(bundle.get(), Plugins::standard(), &mut room, Some(&mut kept)).unwrap();
    assert_eq!(device.input("light-door").err(), Some(Error::Missing));
    assert_eq!(device.input("night-light").err(), Some(Error::Missing));
    assert_eq!(device.output("light-lamp").err(), Some(Error::Missing));
    assert_eq!(device.feedback("button-3").err(), Some(Error::Missing));
    assert_eq!(device.input("light-window\0").err(), Some(Error::Missing));
    assert_eq!(device.input(&"x".repeat(40)).err(), Some(Error::Missing));
}

#[test]
fn a_tick_waits_for_every_input_to_be_wired() {
    let bundle = Words::bundle();
    let (mut room, mut kept) = (zeroed::<DeviceRoom>(), zeroed::<Kept>());
    let mut device = Device::open(bundle.get(), Plugins::standard(), &mut room, Some(&mut kept)).unwrap();
    device.input("light-lamp").unwrap();
    assert_eq!(device.tick().err(), Some(Error::State));
    device.input("light-window").unwrap();
    assert!(device.tick().is_ok());
}

#[test]
fn a_device_ticks_at_its_bundles_pace() {
    let bundle = Words::bundle();
    let (mut room, mut kept) = (zeroed::<DeviceRoom>(), zeroed::<Kept>());
    let device = Device::open(bundle.get(), Plugins::standard(), &mut room, Some(&mut kept)).unwrap();
    assert_eq!(device.tick_us(), 100_000);
}

#[test]
fn natural_readers_need_kept_bytes() {
    let bundle = Words::bundle();
    let mut room = zeroed::<DeviceRoom>();
    assert_eq!(Device::open(bundle.get(), Plugins::standard(), &mut room, None).err(), Some(Error::Argument));
}

#[test]
fn a_room_opens_again_with_nothing_wired() {
    let bundle = Words::bundle();
    let (mut room, mut kept) = (zeroed::<DeviceRoom>(), zeroed::<Kept>());
    {
        let mut device = Device::open(bundle.get(), Plugins::standard(), &mut room, Some(&mut kept)).unwrap();
        for name in INPUTS {
            device.input(name).unwrap();
        }
        device.tick().unwrap();
    }
    let mut device = Device::open(bundle.get(), Plugins::standard(), &mut room, Some(&mut kept)).unwrap();
    assert_eq!(device.tick().err(), Some(Error::State));
}

#[test]
fn presses_that_name_their_class_decide_as_the_vectors() {
    const SOURCES: [&str; 5] = ["button-dark", "button-dim", "button-bright", "button-1", "button-on"];
    let bundle = Words::of("device_label_v1");
    let (mut room, mut kept) = (zeroed::<DeviceRoom>(), zeroed::<Kept>());
    let mut device = Device::open(bundle.get(), Plugins::standard(), &mut room, Some(&mut kept)).unwrap();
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

/// arithmetic.md 16i, "A snapshot" (decision 67): what one unit learnt, taken whole by another of its bundle.
#[test]
fn a_snapshot_carries_what_one_unit_learnt_to_another() {
    let bundle = Words::bundle();
    let (mut room, mut kept) = (zeroed::<DeviceRoom>(), zeroed::<Kept>());
    let mut taught = Device::open(bundle.get(), Plugins::standard(), &mut room, Some(&mut kept)).unwrap();
    let inputs = INPUTS.map(|name| taught.input(name).unwrap());
    let button = taught.feedback(FEEDBACK[0]).unwrap();
    for reading in readings().iter().take(60) {
        for (input, value) in inputs.iter().zip(reading) {
            taught.set(*input, *value);
        }
        taught.press(button).unwrap();
        taught.tick().unwrap();
    }
    let len = taught.snapshot_len().unwrap();
    let mut snapshot = vec![0u8; len];
    assert_eq!(taught.snapshot(&mut snapshot[..len - 1]), Err(Error::Argument));
    assert_eq!(taught.snapshot(&mut snapshot), Ok(len));

    let (mut other_room, mut other_kept) = (zeroed::<DeviceRoom>(), zeroed::<Kept>());
    let mut unit = Device::open(bundle.get(), Plugins::standard(), &mut other_room, Some(&mut other_kept)).unwrap();
    let mut damaged = snapshot.clone();
    damaged[30] ^= 1;
    assert_eq!(unit.load(&damaged), Err(Error::Bundle));
    assert_eq!(unit.load(&snapshot[..len - 1]), Err(Error::Bundle));
    unit.load(&snapshot).unwrap();
    let mut again = vec![0u8; unit.snapshot_len().unwrap()];
    assert_eq!(unit.snapshot(&mut again), Ok(len));
    assert_eq!(again, snapshot);
}
