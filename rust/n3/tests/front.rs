//! n3's public face over the C runtime, as Python's n3.runtime: errors, bundles, the plug-ins offered and a front.
use std::path::PathBuf;

use n3::{Bundle, Error, Front, Plugins, Room, Run};

fn set(name: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../spec/vectors").join(name)
}

/// File bytes at a 4-byte aligned address, as a host reads a bundle before opening it.
struct Words(Vec<u32>, usize);

impl Words {
    fn read(path: PathBuf) -> Self {
        let bytes = std::fs::read(path).unwrap();
        let mut words = vec![0u32; bytes.len().div_ceil(4)];
        unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), words.as_mut_ptr().cast::<u8>(), bytes.len()) };
        Words(words, bytes.len())
    }

    fn bytes(&self) -> &[u8] {
        unsafe { std::slice::from_raw_parts(self.0.as_ptr().cast::<u8>(), self.1) }
    }
}

fn probe() -> Words {
    Words::read(set("leaky_bank_v1").join("probe.blob"))
}

#[test]
fn the_runtime_offers_graph_alone() {
    let offered: Vec<_> = Plugins::standard().iter().map(|p| (p.name(), p.version())).collect();
    assert_eq!(offered, [("graph", 2)]);
}

#[test]
fn a_plugin_the_runtime_does_not_offer_is_unsupported() {
    assert_eq!(Plugins::standard().find("graph", 1).err(), Some(Error::Unsupported));
    assert_eq!(Plugins::standard().find("graph", 3).err(), Some(Error::Unsupported));
    assert_eq!(Plugins::standard().find("conv", 1).err(), Some(Error::Unsupported));
}

#[test]
fn a_front_declares_its_ports() {
    let blob = probe();
    let graph = Plugins::standard().find("graph", 2).unwrap();
    let front = Front::open(graph, Bundle::new(blob.bytes()).unwrap()).unwrap();
    assert_eq!(front.ports().iter().map(|p| p.units).collect::<Vec<_>>(), [1, 14, 2]);
    assert_eq!(front.units(), 17);
    assert_eq!(front.input_bytes(), 1);
}

#[test]
fn an_unaligned_bundle_is_refused() {
    let blob = probe();
    assert_eq!(Bundle::new(&blob.bytes()[1..]).err(), Some(Error::Unsupported));
}

#[test]
fn a_damaged_blob_is_refused_with_the_runtimes_own_error() {
    let blob = probe();
    let graph = Plugins::standard().find("graph", 2).unwrap();
    let truncated = Bundle::new(&blob.bytes()[..8]).unwrap();
    assert_eq!(Front::open(graph, truncated).err(), Some(Error::Bundle));
}

#[test]
fn a_run_gives_the_vectors_units_from_a_fresh_state() {
    let blob = probe();
    let graph = Plugins::standard().find("graph", 2).unwrap();
    let front = Front::open(graph, Bundle::new(blob.bytes()).unwrap()).unwrap();
    let inputs = std::fs::read(set("leaky_bank_v1").join("probe.inputs.bin")).unwrap();
    let expected = std::fs::read(set("leaky_bank_v1").join("probe.units.bin")).unwrap();
    let mut room = Room::new();
    let mut run = Run::new(&front, &mut room).unwrap();
    for (input, want) in inputs.chunks_exact(front.input_bytes()).zip(expected.chunks_exact(4 * front.units())) {
        let want: Vec<i32> = want.as_chunks::<4>().0.iter().map(|&b| i32::from_le_bytes(b)).collect();
        assert_eq!(run.step(input).unwrap(), &want[..]);
    }
}

#[test]
fn a_wrong_input_is_refused_and_the_state_is_kept() {
    let blob = probe();
    let graph = Plugins::standard().find("graph", 2).unwrap();
    let front = Front::open(graph, Bundle::new(blob.bytes()).unwrap()).unwrap();
    let mut room = Room::new();
    let mut run = Run::new(&front, &mut room).unwrap();
    run.step(&[200]).unwrap();
    let before = run.state().to_vec();
    assert_eq!(run.step(&[1, 2]).err(), Some(Error::Argument));
    assert_eq!(run.state(), &before[..]);
    assert_eq!(front.state_bytes(), before.len());
}

#[test]
fn errors_are_the_runtimes_codes() {
    assert_eq!(Error::from_code(-1), Error::Bundle);
    assert_eq!(Error::from_code(-9), Error::Front);
    assert_eq!(Error::from_code(-42), Error::Other(-42));
    assert_eq!(Error::Unsupported.code(), -2);
    assert_eq!(Error::Bundle.to_string(), "N3_ERR_BUNDLE: damaged or inconsistent bundle");
}

#[test]
fn a_room_is_reused_from_a_fresh_state() {
    let blob = probe();
    let graph = Plugins::standard().find("graph", 2).unwrap();
    let front = Front::open(graph, Bundle::new(blob.bytes()).unwrap()).unwrap();
    let mut room = Room::new();
    let first = Run::new(&front, &mut room).unwrap().step(&[200]).unwrap().to_vec();
    let mut run = Run::new(&front, &mut room).unwrap();
    assert_eq!(run.step(&[200]).unwrap(), &first[..]);
}
