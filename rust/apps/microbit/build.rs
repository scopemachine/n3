//! The memory map on the linker's path, and the vector sets N3_SETS names (n³'s front sets when unset) embedded in
//! flash case by case, each blob at a 4-byte aligned address since n³ reads it in place.
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

const SHIPPED: &str = "leaky_bank_v1 conv_v1 graph_v2";

fn main() {
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    fs::write(out.join("memory.x"), include_bytes!("memory.x")).unwrap();
    println!("cargo:rustc-link-search={}", out.display());
    println!("cargo:rerun-if-changed=memory.x");
    println!("cargo:rerun-if-env-changed=N3_SETS");

    let vectors =
        PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap()).join("../../../spec/vectors").canonicalize().unwrap();
    let sets = env::var("N3_SETS").unwrap_or_else(|_| SHIPPED.to_owned());
    let mut statics = String::new();
    let mut cases = Vec::new();
    for set in sets.split_whitespace() {
        let folder = vectors.join(set);
        println!("cargo:rerun-if-changed={}", folder.display());
        let manifest: serde_json::Value = serde_json::from_slice(&fs::read(folder.join("manifest.json")).unwrap())
            .unwrap_or_else(|e| panic!("{set}: its manifest does not read: {e}"));
        let runs = &manifest["runs"];
        let (name, version) = (runs["name"].as_str().expect("a front set"), runs["version"].as_u64().unwrap());
        for case in manifest["cases"].as_array().unwrap() {
            let file = |key: &str| folder.join(case[key].as_str().unwrap());
            let blob = file("blob");
            let i = cases.len();
            statics += &format!(
                "static BLOB_{i}: n3e::Aligned<[u8; {}]> = n3e::Aligned(*include_bytes!({:?}));\n",
                fs::metadata(&blob).unwrap().len(),
                path(&blob)
            );
            cases.push(format!(
                "Case {{ set: {set:?}, name: {:?}, runs: c{name:?}, version: {version}, blob: n3e::Bundle::from_aligned(&BLOB_{i}), \
                 inputs: include_bytes!({:?}), units: include_bytes!({:?}) }},\n",
                case["name"].as_str().unwrap(),
                path(&file("inputs")),
                path(&file("units"))
            ));
        }
    }
    let code = format!(
        "pub struct Case {{\n    pub set: &'static str,\n    pub name: &'static str,\n    pub runs: &'static core::ffi::CStr,\n    \
         pub version: u16,\n    pub blob: n3e::Bundle<'static>,\n    pub inputs: &'static [u8],\n    pub units: &'static [u8],\n}}\n\n\
         {statics}\npub static CASES: [Case; {}] = [\n{}];\n",
        cases.len(),
        cases.concat()
    );
    fs::write(out.join("cases.rs"), code).unwrap();
}

fn path(p: &Path) -> String {
    p.display().to_string()
}
