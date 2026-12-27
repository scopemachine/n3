//! The folder `n3 build` wrote for a device (deployment.md, "What a build writes"), as this binding compiles it: with
//! N3_BUILT set, that of python/tests/outside/project (tools/check.sh writes it and runs this; unset, nothing is tested).
use n3::{Bundle, Device, DeviceRoom, Plugins};

#[test]
fn the_folders_own_c_runs_its_device_in_the_block_its_project_states() {
    let Some(built) = option_env!("N3_BUILT") else { return };
    assert_eq!(Plugins::standard().iter().map(|p| p.name()).collect::<Vec<_>>(), ["graph", "holds"]);
    assert_eq!(n3_sys::N3_DEVICE_BYTES, 8192);
    let bytes = std::fs::read(format!("{built}/board.n3b")).unwrap();
    let mut words = vec![0u32; bytes.len().div_ceil(4)];
    // SAFETY: as many bytes as `words` holds, into it.
    unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), words.as_mut_ptr().cast::<u8>(), bytes.len()) };
    // SAFETY: `words` outlives the bundle and holds its bytes.
    let bundle = Bundle::new(unsafe { std::slice::from_raw_parts(words.as_ptr().cast::<u8>(), bytes.len()) }).unwrap();
    let (mut block, mut room) = (vec![0u64; n3_sys::N3_DEVICE_BYTES / 8], Box::new(DeviceRoom::new()));
    let mut device = Device::open(&mut block, bundle, Plugins::standard(), &mut room).unwrap();
    let held = std::cell::Cell::new(false);
    let mut pads = |frame: &mut [u8]| frame.copy_from_slice(&[0, if held.get() { 255 } else { 0 }, 0, 0]);
    device.frame("pads", &mut pads).unwrap();
    let (lamp, button) = (device.output("lamp").unwrap(), device.feedback("button").unwrap());
    let mut late = Vec::new();
    for tick in 0..400 {
        held.set(tick / 20 % 2 == 1);
        let decided = device.tick().unwrap().decision(lamp);
        if tick % 20 == 19 && decided != Some(u8::from(held.get())) {
            device.press(button).unwrap();
        }
        if tick >= 200 && tick % 20 >= 5 {
            late.push(decided == Some(u8::from(held.get())));
        }
    }
    assert!(late.iter().all(|right| *right), "corrected, the lamp follows the second pad");
}
