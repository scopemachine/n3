//! n³'s C runtime and the plug-ins it ships, compiled for the target with n³'s warnings, and the bindings generated
//! from the same headers; and N3_DEVICE_BYTES, the block of the device N3_DEVICE names in the project N3_PROJECT
//! (deployment.md, "A device's block"), when both are set. With N3_BUILT, the absolute path of the folder `n3 build` wrote
//! for a device, all of it comes from there: the C runtime, the cores of the device's intakes and the block.
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

const WARNINGS: [&str; 10] = [
    "-std=c99",
    "-Wall",
    "-Wextra",
    "-Wpedantic",
    "-Wshadow",
    "-Wstrict-prototypes",
    "-Wcast-qual",
    "-Wconversion",
    "-Werror",
    "-fno-strict-aliasing",
];
const INCLUDES: [&str; 4] = ["n3/include", "n3/src", "n3_plugins", "ports/n3_port"];
const SOURCES: [&str; 3] = ["n3/src", "n3_plugins", "ports/n3_port"];
const HEADERS: [&str; 3] = ["n3/include/n3.h", "n3_plugins/n3_plugins.h", "ports/n3_port/n3_port.h"];

fn main() {
    let built = built_folder();
    let runtime = built.clone().unwrap_or_else(|| {
        PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap()).join("../../runtime").canonicalize().unwrap()
    });
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    device_bytes(built.as_deref());

    let structs = public_structs(&runtime);
    fs::write(out.join("layout.c"), layout_c(&structs)).unwrap();
    fs::write(out.join("layout.rs"), layout_rs(&structs)).unwrap();

    let mut c = cc::Build::new();
    c.includes(INCLUDES.map(|dir| runtime.join(dir)));
    WARNINGS.iter().for_each(|flag| {
        c.flag(flag);
    });
    c.files(c_files(&runtime)).file(out.join("layout.c")).compile("n3");

    let bindings = bindgen::Builder::default()
        .header_contents("n3_sys.h", &HEADERS.map(|h| format!("#include \"{}\"\n", runtime.join(h).display())).concat())
        .clang_args(INCLUDES.map(|dir| format!("-I{}", runtime.join(dir).display())))
        .clang_arg("-std=c99")
        .allowlist_item("n3_.*|N3_.*")
        .use_core()
        .default_macro_constant_type(bindgen::MacroTypeVariation::Signed)
        .parse_callbacks(Box::new(bindgen::CargoCallbacks::new()));
    bindings.generate().expect("n3.h binds").write_to_file(out.join("bindings.rs")).unwrap();

    SOURCES.iter().chain(&HEADERS).for_each(|p| println!("cargo:rerun-if-changed={}", runtime.join(p).display()));
}

/// The folder N3_BUILT names, one `n3 build` wrote.
fn built_folder() -> Option<PathBuf> {
    println!("cargo:rerun-if-env-changed=N3_BUILT");
    let named = env::var("N3_BUILT").ok().filter(|path| !path.is_empty()).map(PathBuf::from)?;
    assert!(named.is_absolute(), "N3_BUILT must be the absolute path of a folder n3 build wrote, not {named:?}");
    assert!(named.join("written-by-n3.txt").is_file(), "N3_BUILT {named:?} is not a folder n3 build wrote");
    Some(named)
}

/// `pub const N3_DEVICE_BYTES` for the device N3_DEVICE names in the project file N3_PROJECT: its `bytes` in its
/// `[[devices]]` table, read strictly (`name = "..."` and `bytes = <integer>` lines). Both unset: that of the one device
/// a `built` folder is for, when its project states it, else 0; a file, a device or a `bytes` that is missing is refused.
fn device_bytes(built: Option<&Path>) {
    println!("cargo:rerun-if-env-changed=N3_PROJECT");
    println!("cargo:rerun-if-env-changed=N3_DEVICE");
    let out = PathBuf::from(env::var("OUT_DIR").unwrap()).join("device_bytes.rs");
    let (mut project, mut device) =
        (env::var("N3_PROJECT").unwrap_or_default(), env::var("N3_DEVICE").unwrap_or_default());
    let own = built.map(|folder| folder.join("device.toml")).filter(|file| file.is_file());
    if let (true, Some(own)) = (project.is_empty() && device.is_empty(), own) {
        let text = fs::read_to_string(&own).unwrap();
        let name = text.lines().find_map(|line| line.strip_prefix("name = \"")?.strip_suffix('"'));
        (project, device) = (own.display().to_string(), name.expect("device.toml names its device").to_owned());
    }
    if project.is_empty() && device.is_empty() {
        fs::write(
            out,
            "/// No project named (N3_PROJECT, N3_DEVICE): no block's bytes.\npub const N3_DEVICE_BYTES: usize = 0;\n",
        )
        .unwrap();
        return;
    }
    assert!(Path::new(&project).is_absolute(), "N3_PROJECT must be the absolute path of an n3.toml, not {project:?}");
    assert!(!device.is_empty(), "N3_PROJECT is set without N3_DEVICE");
    println!("cargo:rerun-if-changed={project}");
    let text = fs::read_to_string(&project).unwrap_or_else(|e| panic!("N3_PROJECT {project}: {e}"));
    let bytes = device_bytes_in(&text, &device).unwrap_or_else(|why| panic!("N3_PROJECT {project}: {why}"));
    fs::write(out, format!("/// The bytes of the block device {device:?} is given (deployment.md).\npub const N3_DEVICE_BYTES: usize = {bytes};\n"))
        .unwrap();
}

/// The `bytes` of the `[[devices]]` table named `device`.
fn device_bytes_in(text: &str, device: &str) -> Result<u64, String> {
    let (mut in_devices, mut named, mut bytes, mut found) = (false, false, None, false);
    for line in text.lines().map(|l| l.split('#').next().unwrap_or("").trim()).filter(|l| !l.is_empty()) {
        if line.starts_with('[') {
            if found && named {
                break;
            }
            in_devices = line == "[[devices]]";
            (named, bytes) = (false, None);
        } else if in_devices {
            let Some((key, value)) = line.split_once('=') else { continue };
            match key.trim() {
                "name" => named = value.trim().trim_matches('"') == device,
                "bytes" => bytes = Some(value.trim().replace('_', "")),
                _ => {}
            }
        }
        found = found || (named && in_devices);
        if named && in_devices && bytes.is_some() {
            break;
        }
    }
    if !found {
        return Err(format!("no [[devices]] named {device:?}"));
    }
    let value = bytes.ok_or_else(|| format!("device {device:?} has no bytes"))?;
    value.parse().map_err(|_| format!("device {device:?}: bytes = {value} is not an integer"))
}

/// The runtime's C, and the cores of a device's intakes, a folder each in `n3_plugins`.
fn c_files(runtime: &Path) -> Vec<PathBuf> {
    let listed = |dir: PathBuf| fs::read_dir(dir).unwrap().map(|e| e.unwrap().path());
    let cores = listed(runtime.join("n3_plugins")).filter(|p| p.is_dir());
    let mut files: Vec<PathBuf> = SOURCES
        .iter()
        .map(|dir| runtime.join(dir))
        .chain(cores)
        .flat_map(listed)
        .filter(|p| p.extension().is_some_and(|x| x == "c"))
        .collect();
    files.sort();
    files
}

/// Every struct the public headers name with a typedef (`} n3_..._t;`).
fn public_structs(runtime: &Path) -> Vec<String> {
    HEADERS
        .iter()
        .flat_map(|h| fs::read_to_string(runtime.join(h)).unwrap().lines().map(str::to_owned).collect::<Vec<_>>())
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
