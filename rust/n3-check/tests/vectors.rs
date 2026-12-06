//! The plug-in sets n³ ships, through n3, case by case as test_plugins runs them (front.md, 5 and 6).
use std::path::{Path, PathBuf};

use n3::{Bundle, Front, Plugins, Room};
use n3_check::{plugin_case, Failure, Timing};

const SHIPPED: [&str; 3] = ["conv_v1", "leaky_bank_v1", "graph_v1"];

fn vectors() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../spec/vectors")
}

struct Case {
    blob: Vec<u32>,
    blob_len: usize,
    inputs: Vec<u8>,
    units: Vec<u8>,
}

impl Case {
    fn blob(&self) -> Bundle<'_> {
        let bytes = unsafe { std::slice::from_raw_parts(self.blob.as_ptr().cast::<u8>(), self.blob_len) };
        Bundle::new(bytes).unwrap()
    }
}

fn cases(set: &Path) -> (String, u16, Vec<(String, Case)>) {
    let manifest: serde_json::Value =
        serde_json::from_slice(&std::fs::read(set.join("manifest.json")).unwrap()).unwrap();
    let read = |case: &serde_json::Value, key: &str| std::fs::read(set.join(case[key].as_str().unwrap())).unwrap();
    let cases = manifest["cases"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| {
            let bytes = read(c, "blob");
            let mut blob = vec![0u32; bytes.len().div_ceil(4)];
            unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), blob.as_mut_ptr().cast::<u8>(), bytes.len()) };
            let case = Case { blob, blob_len: bytes.len(), inputs: read(c, "inputs"), units: read(c, "units") };
            (c["name"].as_str().unwrap().to_owned(), case)
        })
        .collect();
    let plugin = &manifest["plugin"];
    (plugin["name"].as_str().unwrap().to_owned(), plugin["version"].as_u64().unwrap() as u16, cases)
}

fn run(name: &str, version: u16, case: &Case, now: impl FnMut() -> u32) -> Result<Timing, Failure> {
    let plugin = Plugins::standard().find(name, version).expect("the runtime offers the set's plug-in");
    let front = Front::open(plugin, case.blob()).map_err(Failure::Open)?;
    plugin_case(&front, &mut Room::new(), &case.inputs, &case.units, now)
}

#[test]
fn every_shipped_plugin_set_holds_through_the_runtime() {
    for set in SHIPPED {
        let (name, version, cases) = cases(&vectors().join(set));
        assert!(!cases.is_empty(), "{set} has no case");
        for (case_name, case) in &cases {
            assert!(matches!(run(&name, version, case, || 0), Ok(t) if t.steps > 0), "{set}/{case_name}");
        }
    }
}

#[test]
fn a_damaged_case_is_named_with_its_step() {
    let (name, version, mut cases) = cases(&vectors().join("leaky_bank_v1"));
    let (_, case) = cases.iter_mut().find(|(n, _)| n == "two-means").unwrap();
    case.units[8] ^= 1;
    assert_eq!(run(&name, version, case, || 0), Err(Failure::Differ { step: 0 }));
}

#[test]
fn units_that_are_not_whole_steps_are_refused() {
    let (name, version, mut cases) = cases(&vectors().join("leaky_bank_v1"));
    let case = &mut cases[0].1;
    case.units.truncate(case.units.len() - 4);
    assert_eq!(run(&name, version, case, || 0), Err(Failure::Shape));
}

#[test]
fn a_timed_case_reads_the_clock_around_each_step_alone() {
    let (name, version, cases) = cases(&vectors().join("leaky_bank_v1"));
    let case = &cases[0].1;
    let steps = run(&name, version, case, || 0).unwrap().steps;
    let mut clock = 0u32;
    let tick = || {
        clock = clock.wrapping_add(1);
        clock
    };
    assert_eq!(run(&name, version, case, tick), Ok(Timing { steps, worst: 1, total: steps as u64 }));
}
