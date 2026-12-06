//! n³'s C runtime and the plug-ins it ships, compiled for the target with n³'s warnings, and the bindings generated
//! from the same headers at the same limits: a project's header named by N3_LIMITS (deployment.md, "A device's
//! limits").
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

const WARNINGS: [&str; 8] = [
    "-std=c99",
    "-Wall",
    "-Wextra",
    "-Wpedantic",
    "-Wshadow",
    "-Wstrict-prototypes",
    "-Wcast-qual",
    "-Werror",
];
const INCLUDES: [&str; 4] = ["n3/include", "n3/src", "n3_plugins", "ports/n3_port"];
const SOURCES: [&str; 3] = ["n3/src", "n3_plugins", "ports/n3_port"];
const HEADERS: [&str; 3] = ["n3/include/n3.h", "n3_plugins/n3_plugins.h", "ports/n3_port/n3_port.h"];

fn main() {
    let runtime = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap())
        .join("../../runtime")
        .canonicalize()
        .unwrap();
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    let limits = limits_header();
    let limits_define = limits.as_ref().map(|header| format!("\"{}\"", header.display()));

    let structs = public_structs(&runtime);
    fs::write(out.join("layout.c"), layout_c(&structs)).unwrap();
    fs::write(out.join("layout.rs"), layout_rs(&structs)).unwrap();

    let mut c = cc::Build::new();
    c.includes(INCLUDES.map(|dir| runtime.join(dir)));
    WARNINGS.iter().for_each(|flag| {
        c.flag(flag);
    });
    if let Some(define) = &limits_define {
        c.define("N3_LIMITS", define.as_str());
    }
    c.files(c_files(&runtime)).file(out.join("layout.c")).compile("n3");

    let mut bindings = bindgen::Builder::default()
        .header_contents(
            "n3_sys.h",
            &HEADERS
                .map(|h| format!("#include \"{}\"\n", runtime.join(h).display()))
                .concat(),
        )
        .clang_args(INCLUDES.map(|dir| format!("-I{}", runtime.join(dir).display())))
        .clang_arg("-std=c99")
        .allowlist_item("n3_.*|N3_.*")
        .use_core()
        .default_macro_constant_type(bindgen::MacroTypeVariation::Signed)
        .parse_callbacks(Box::new(bindgen::CargoCallbacks::new()));
    if let Some(define) = &limits_define {
        bindings = bindings.clang_arg(format!("-DN3_LIMITS={define}"));
    }
    bindings
        .generate()
        .expect("n3.h binds")
        .write_to_file(out.join("bindings.rs"))
        .unwrap();

    SOURCES
        .iter()
        .chain(&HEADERS)
        .for_each(|p| println!("cargo:rerun-if-changed={}", runtime.join(p).display()));
}

/// The header N3_LIMITS names, also handed to the tests (N3_SYS_LIMITS, empty for n³'s defaults).
fn limits_header() -> Option<PathBuf> {
    println!("cargo:rerun-if-env-changed=N3_LIMITS");
    let header = env::var("N3_LIMITS").ok().filter(|p| !p.is_empty()).map(|p| {
        // A build script runs in its own crate's folder, so a relative path would not be the caller's.
        assert!(
            Path::new(&p).is_absolute(),
            "N3_LIMITS must be an absolute path, not {p}"
        );
        PathBuf::from(&p)
            .canonicalize()
            .unwrap_or_else(|_| panic!("N3_LIMITS names {p}, which does not exist"))
    });
    if let Some(h) = &header {
        println!("cargo:rerun-if-changed={}", h.display());
    }
    println!(
        "cargo:rustc-env=N3_SYS_LIMITS={}",
        header.as_ref().map_or(String::new(), |h| h.display().to_string())
    );
    header
}

fn c_files(runtime: &Path) -> Vec<PathBuf> {
    let mut files: Vec<PathBuf> = SOURCES
        .iter()
        .flat_map(|dir| fs::read_dir(runtime.join(dir)).unwrap().map(|e| e.unwrap().path()))
        .filter(|p| p.extension().is_some_and(|x| x == "c"))
        .collect();
    files.sort();
    files
}

/// Every struct the public headers name with a typedef (`} n3_..._t;`).
fn public_structs(runtime: &Path) -> Vec<String> {
    HEADERS
        .iter()
        .flat_map(|h| {
            fs::read_to_string(runtime.join(h))
                .unwrap()
                .lines()
                .map(str::to_owned)
                .collect::<Vec<_>>()
        })
        .filter_map(|line| Some(line.strip_prefix("} ")?.strip_suffix(';')?.to_owned()))
        .filter(|name| name.starts_with("n3_") && name.ends_with("_t"))
        .collect()
}

/// Each struct's [size, alignment] as the C compiler lays it out (C99 has no alignof: a char before it).
fn layout_c(structs: &[String]) -> String {
    let mut c =
        String::from("#include <stddef.h>\n#include \"n3.h\"\n#include \"n3_plugins.h\"\n#include \"n3_port.h\"\n");
    structs
        .iter()
        .enumerate()
        .for_each(|(i, s)| c += &format!("typedef struct {{ char c; {s} t; }} n3_sys_align_{i};\n"));
    c += &format!(
        "extern const size_t n3_sys_layout[{}][2];\nconst size_t n3_sys_layout[{}][2] = {{\n",
        structs.len(),
        structs.len()
    );
    structs
        .iter()
        .enumerate()
        .for_each(|(i, s)| c += &format!("    {{sizeof({s}), offsetof(n3_sys_align_{i}, t)}},\n"));
    c + "};\n"
}

fn layout_rs(structs: &[String]) -> String {
    let n = structs.len();
    let names: String = structs.iter().map(|s| format!("\"{s}\", ")).collect();
    let rust: String = structs
        .iter()
        .map(|s| format!("[core::mem::size_of::<crate::{s}>(), core::mem::align_of::<crate::{s}>()], "))
        .collect();
    format!(
        "pub const NAMES: [&str; {n}] = [{names}];\n\
         pub const RUST: [[usize; 2]; {n}] = [{rust}];\n\
         extern \"C\" {{ static n3_sys_layout: [[usize; 2]; {n}]; }}\n\
         pub fn compiled() -> &'static [[usize; 2]; {n}] {{ unsafe {{ &*core::ptr::addr_of!(n3_sys_layout) }} }}\n"
    )
}
