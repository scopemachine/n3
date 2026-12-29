//! The binding: n3.h as bindgen reads it is what the C compiler builds, and its constants are the header's.
use std::path::PathBuf;

use n3e::sys::*;

fn vectors() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../spec/vectors")
}

/// A bundle at a 4-byte aligned address, as n³ reads it in place.
fn aligned(bytes: &[u8]) -> Vec<u32> {
    let mut words = vec![0u32; bytes.len().div_ceil(4)];
    unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), words.as_mut_ptr().cast::<u8>(), bytes.len()) };
    words
}

fn open_view(bytes: &[u8]) -> i32 {
    let words = aligned(bytes);
    let mut view: n3_view_t = unsafe { std::mem::zeroed() };
    unsafe { n3_view_open(&mut view, words.as_ptr().cast(), bytes.len(), &n3_cores) }
}

#[test]
fn every_struct_has_the_c_compilers_size_and_alignment() {
    for name in [
        "n3_view_t",
        "n3_view_state_t",
        "n3_reader_state_t",
        "n3_examples_t",
        "n3_health_t",
        "n3_device_report_t",
        "n3_pace_t",
    ] {
        assert!(layout::NAMES.contains(&name), "{name} is not probed");
    }
    for ((name, rust), compiled) in layout::NAMES.iter().zip(layout::RUST).zip(layout::compiled()) {
        assert_eq!(rust, *compiled, "{name}: [size, alignment] in Rust against the C compiler's");
    }
}

#[test]
fn the_constants_are_the_headers() {
    assert_eq!((N3_OK, N3_ERR_BUNDLE, N3_MAX_HOSTED, N3_CARD_BYTES), (0, -1, 253, 16));
    assert_eq!((N3_EXAMPLES_FEATURES, N3_ACT_FEATURES), (128, 256));
}

#[test]
fn a_runtime_built_alone_has_no_cores() {
    // SAFETY: a constant of the C runtime.
    assert_eq!(unsafe { n3_cores.count }, 0);
}

#[test]
fn a_device_block_that_does_not_fit_is_refused_untouched() {
    let data = std::fs::read(vectors().join("device_v1/device.n3b")).unwrap();
    let bundle = aligned(&data);
    let mut needs = 0usize;
    let mut refusal =
        n3_refusal_t { refusal_bytes: core::mem::size_of::<n3_refusal_t>() as u16, at: 0xAB, part: 0, offset: 7 };
    let needs_status =
        unsafe { n3_device_needs(bundle.as_ptr().cast(), data.len(), &n3_cores, &mut needs, &mut refusal) };
    assert_eq!((needs_status, refusal.at, refusal.part), (N3_OK, N3_AT_NONE as u8, N3_NO_PART as u8));
    let mut block = vec![0xA5A5_A5A5_A5A5_A5A5u64; needs / 8 + 1];
    let mut device: *mut n3_device_t = std::ptr::null_mut();
    let open = |block: *mut u8, bytes: usize, device: &mut *mut n3_device_t| unsafe {
        n3_device_open(block.cast(), bytes, bundle.as_ptr().cast(), data.len(), &n3_cores, device, std::ptr::null_mut())
    };
    let at = block.as_mut_ptr().cast::<u8>();
    assert_eq!(open(at, needs - 8, &mut device), N3_ERR_BUFFER);
    assert_eq!(open(unsafe { at.add(4) }, needs, &mut device), N3_ERR_ARGUMENT);
    assert!(block.iter().all(|&w| w == 0xA5A5_A5A5_A5A5_A5A5), "a refused open wrote to the block");
    assert!(device.is_null());
    assert_eq!(open(at, needs, &mut device), N3_OK);
    assert!(!device.is_null());
}

#[test]
fn an_intact_bundle_opens() {
    assert_eq!(open_view(&std::fs::read(vectors().join("view_v1/view.n3b")).unwrap()), N3_OK);
}

#[test]
fn a_damaged_bundle_is_refused_with_the_runtimes_own_error() {
    let mut data = std::fs::read(vectors().join("view_v1/view.n3b")).unwrap();
    data[0] ^= 0xFF;
    assert_eq!(open_view(&data), N3_ERR_BUNDLE);
}

/// The crate's rule (docs/runtimes.md): the safe face has every call and every field of a tick that n3.h marks `@stable`.
#[test]
fn the_safe_face_has_all_that_is_stable() {
    let crate_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let header = std::fs::read_to_string(crate_root.join("runtime/n3/include/n3.h")).unwrap();
    let face: String = ["device.rs", "tick.rs", "refusal.rs"]
        .iter()
        .flat_map(|file| {
            let text = std::fs::read_to_string(crate_root.join("src").join(file)).unwrap();
            text.lines()
                .filter(|line| !line.trim_start().starts_with("//"))
                .map(|line| format!("{line}\n"))
                .collect::<Vec<_>>()
        })
        .collect();

    let calls: Vec<&str> = header
        .split(';')
        .zip(header.split(';').skip(1))
        .filter(|(_, after)| after.trim_start_matches(' ').starts_with("/* @stable"))
        .filter_map(|(call, _)| {
            call.rfind("\nint n3_device_").or(call.rfind("\nuint32_t n3_device_")).map(|at| &call[at..])
        })
        .map(|call| &call[call.find("n3_device_").unwrap()..call.find('(').unwrap()])
        .collect();
    assert!(calls.contains(&"n3_device_open") && calls.contains(&"n3_device_reset") && calls.len() >= 14, "{calls:?}");
    let missing: Vec<_> = calls.iter().filter(|call| !face.contains(&format!("{call}("))).collect();
    assert!(missing.is_empty(), "stable, and not in the safe face: {missing:?}");

    let report = &header[..header.find("} n3_device_report_t;").unwrap()];
    let report = &report[report.rfind("typedef struct {").unwrap()..];
    let fields: Vec<&str> = report
        .lines()
        .skip(1)
        .filter_map(|line| line.split_once(';').map(|(fields, _)| fields))
        .flat_map(|fields| fields.split(','))
        .map(|field| field.rsplit([' ', '*']).next().unwrap())
        .collect();
    assert!(fields.contains(&"night") && fields.contains(&"frame_len") && fields.len() >= 20, "{fields:?}");
    let missing: Vec<_> = fields.iter().filter(|field| !face.contains(&format!("report.{field}"))).collect();
    assert!(missing.is_empty(), "fields of a tick not in the safe face: {missing:?}");
}
