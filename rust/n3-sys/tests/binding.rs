//! The binding: n3.h as bindgen reads it is what the C compiler builds, and its constants are the header's.
use std::ffi::CStr;
use std::path::PathBuf;

use n3_sys::*;

fn vectors() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../spec/vectors")
}

/// A bundle at a 4-byte aligned address, as n³ reads it in place.
fn aligned(bytes: &[u8]) -> Vec<u32> {
    let mut words = vec![0u32; bytes.len().div_ceil(4)];
    unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), words.as_mut_ptr().cast::<u8>(), bytes.len()) };
    words
}

fn open_node(bytes: &[u8]) -> i32 {
    let words = aligned(bytes);
    let mut node: n3_node_t = unsafe { std::mem::zeroed() };
    unsafe { n3_node_open(&mut node, words.as_ptr().cast(), bytes.len(), &n3_standard_plugins) }
}

#[test]
fn every_struct_has_the_c_compilers_size_and_alignment() {
    for name in [
        "n3_node_t",
        "n3_node_state_t",
        "n3_reader_state_t",
        "n3_natural_t",
        "n3_health_t",
        "n3_device_t",
        "n3_pace_t",
    ] {
        assert!(layout::NAMES.contains(&name), "{name} is not probed");
    }
    for ((name, rust), compiled) in layout::NAMES.iter().zip(layout::RUST).zip(layout::compiled()) {
        assert_eq!(
            rust, *compiled,
            "{name}: [size, alignment] in Rust against the C compiler's"
        );
    }
}

#[test]
fn the_constants_are_the_headers() {
    assert_eq!((N3_OK, N3_ERR_BUNDLE, N3_MAX_HOSTED, N3_CARD_BYTES), (0, -1, 13, 16));
    assert_eq!(N3_NATURAL_PAIRS, 65 * 66 / 2);
}

#[test]
fn the_device_limits_are_the_named_headers() {
    let header = env!("N3_SYS_LIMITS");
    let expected = if header.is_empty() {
        4
    } else {
        let text = std::fs::read_to_string(header).unwrap();
        let line = text
            .lines()
            .find(|l| l.starts_with("#define N3_DEVICE_MAX_NODES "))
            .unwrap();
        line.split_whitespace().nth(2).unwrap().parse().unwrap()
    };
    assert_eq!(N3_DEVICE_MAX_NODES, expected);
}

#[test]
fn the_runtime_offers_graph_alone() {
    let plugins = unsafe { &n3_standard_plugins };
    let offered: Vec<(String, u16)> = (0..plugins.count as usize)
        .map(|i| unsafe {
            let plugin = &**plugins.list.add(i);
            (CStr::from_ptr(plugin.name).to_str().unwrap().to_owned(), plugin.version)
        })
        .collect();
    assert_eq!(offered, [("graph".to_owned(), 1)]);
}

#[test]
fn a_device_compiled_at_other_limits_is_refused_untouched() {
    let data = std::fs::read(vectors().join("device_v1/device.n3b")).unwrap();
    let bundle = aligned(&data);
    let mut device = unsafe { Box::<n3_device_t>::new_zeroed().assume_init() };
    let mut kept = unsafe { Box::<n3_device_kept_t>::new_zeroed().assume_init() };
    let (device_bytes, kept_bytes) = (size_of::<n3_device_t>(), size_of::<n3_device_kept_t>());
    unsafe { std::ptr::write_bytes(&mut *device as *mut n3_device_t as *mut u8, 0xA5, device_bytes) };
    let open = |device: &mut n3_device_t, kept: &mut n3_device_kept_t, sizes: (usize, usize)| unsafe {
        n3_device_open_sized(
            device,
            sizes.0,
            bundle.as_ptr().cast(),
            data.len(),
            &n3_standard_plugins,
            kept,
            sizes.1,
        )
    };
    assert_eq!(
        open(&mut device, &mut kept, (device_bytes + 4, kept_bytes)),
        N3_ERR_UNSUPPORTED
    );
    assert_eq!(
        open(&mut device, &mut kept, (device_bytes, kept_bytes - 8)),
        N3_ERR_UNSUPPORTED
    );
    let bytes = unsafe { std::slice::from_raw_parts(&*device as *const n3_device_t as *const u8, device_bytes) };
    assert!(bytes.iter().all(|&b| b == 0xA5), "a refused open wrote to the device");
    assert_eq!(open(&mut device, &mut kept, (device_bytes, kept_bytes)), N3_OK);
}

#[test]
fn an_intact_bundle_opens() {
    assert_eq!(
        open_node(&std::fs::read(vectors().join("node_v1/node.n3b")).unwrap()),
        N3_OK
    );
}

#[test]
fn a_damaged_bundle_is_refused_with_the_runtimes_own_error() {
    let mut data = std::fs::read(vectors().join("node_v1/node.n3b")).unwrap();
    data[0] ^= 0xFF;
    assert_eq!(open_node(&data), N3_ERR_BUNDLE);
}
