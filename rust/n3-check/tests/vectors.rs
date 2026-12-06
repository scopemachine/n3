//! The plug-in sets n³ ships, through the binding, case by case as test_plugins runs them (front.md, 5 and 6).
use std::path::{Path, PathBuf};

use n3_check::{offered, plugin_case, Failure, Work};

const SHIPPED: [&str; 3] = ["conv_v1", "leaky_bank_v1", "graph_v1"];

fn vectors() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../spec/vectors")
}

fn aligned(bytes: &[u8]) -> Vec<u32> {
    let mut words = vec![0u32; bytes.len().div_ceil(4)];
    unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), words.as_mut_ptr().cast::<u8>(), bytes.len()) };
    words
}

fn bytes_of(words: &[u32], len: usize) -> &[u8] {
    unsafe { std::slice::from_raw_parts(words.as_ptr().cast::<u8>(), len) }
}

struct Case {
    blob: Vec<u8>,
    inputs: Vec<u8>,
    units: Vec<u8>,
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
            let case = Case {
                blob: read(c, "blob"),
                inputs: read(c, "inputs"),
                units: read(c, "units"),
            };
            (c["name"].as_str().unwrap().to_owned(), case)
        })
        .collect();
    let plugin = &manifest["plugin"];
    (
        plugin["name"].as_str().unwrap().to_owned(),
        plugin["version"].as_u64().unwrap() as u16,
        cases,
    )
}

fn run(name: &str, version: u16, case: &Case) -> Result<usize, Failure> {
    let plugin = offered(name, version).expect("the runtime offers the set's plug-in");
    let blob = aligned(&case.blob);
    plugin_case(
        plugin,
        bytes_of(&blob, case.blob.len()),
        &case.inputs,
        &case.units,
        &mut Box::new(Work::new()),
    )
}

#[test]
fn every_shipped_plugin_set_holds_through_the_binding() {
    for set in SHIPPED {
        let (name, version, cases) = cases(&vectors().join(set));
        assert!(!cases.is_empty(), "{set} has no case");
        for (case_name, case) in &cases {
            assert!(
                matches!(run(&name, version, case), Ok(steps) if steps > 0),
                "{set}/{case_name}"
            );
        }
    }
}

#[test]
fn a_damaged_case_is_named_with_its_step() {
    let (name, version, mut cases) = cases(&vectors().join("leaky_bank_v1"));
    let (_, case) = cases.iter_mut().find(|(n, _)| n == "two-means").unwrap();
    case.units[8] ^= 1;
    assert_eq!(run(&name, version, case), Err(Failure::Differ { step: 0 }));
}

#[test]
fn a_plugin_the_runtime_does_not_offer_is_not_found() {
    assert!(offered("graph", 1).is_some());
    assert!(offered("graph", 2).is_none());
    assert!(offered("conv", 1).is_none());
}

#[test]
fn an_unaligned_blob_is_refused_before_the_plugin_reads_it() {
    let (name, version, cases) = cases(&vectors().join("leaky_bank_v1"));
    let case = &cases[0].1;
    let words = aligned(&[&[0u8][..], &case.blob].concat());
    let shifted = &bytes_of(&words, case.blob.len() + 1)[1..];
    let plugin = offered(&name, version).unwrap();
    let outcome = plugin_case(plugin, shifted, &case.inputs, &case.units, &mut Box::new(Work::new()));
    assert_eq!(outcome, Err(Failure::Unaligned));
}

#[test]
fn inputs_that_are_not_whole_steps_are_refused() {
    let (name, version, cases) = cases(&vectors().join("leaky_bank_v1"));
    let case = &cases[0].1;
    let short = Case {
        blob: case.blob.clone(),
        inputs: case.inputs.clone(),
        units: case.units[..case.units.len() - 4].to_vec(),
    };
    assert_eq!(run(&name, version, &short), Err(Failure::Shape));
}
