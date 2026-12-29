# n³ from Rust

n³ is a flexible and efficient engine for local adaptive systems: small devices, machines and robots that learn what their
person wants from a few presses of a button, where the sensors are. This crate runs a device in a firmware or on a computer: `no_std`, without
allocation, over n³'s C runtime, which it compiles for your target. The same bundle gives the same result everywhere, bit for
bit.

You describe the device in one file, and n³'s Python package tries it on your computer and builds it:

```text
pipx install n3e       # the n3 command, on its own; or: uv tool install n3e
n3 new lamp            # a small project: a lamp that learns when you want it on
n3 try lamp/n3.toml    # played on this computer
n3 build lamp/n3.toml  # writes the folder the device's firmware compiles
```

Then set `N3_BUILT` to the absolute path of that folder when you run `cargo build`: this crate compiles the C in it, and
`n3e::DEVICE_BYTES` is the memory your file gives the device. Use the crate and the Python package in the same version.

```rust
use n3e::{Bundle, Device, DeviceRoom, Result};

/// `bundle` is `n3e::include_bundle!` of the folder's `.n3b`;
/// `block`, `[0u64; n3e::block_words(n3e::DEVICE_BYTES)]`.
fn run(
    bundle: Bundle, block: &mut [u64], room: &mut DeviceRoom,
    read_light: fn() -> i32, pressed: fn() -> bool, set_lamp: fn(bool), wait: fn(u32),
) -> Result<()> {
    let mut device = Device::open(block, bundle, room)?;
    let (light, lamp, button) = (device.input("light")?, device.output("lamp")?, device.feedback("button")?);
    let tick_us = device.tick_us();
    loop {
        device.set(light, read_light());
        if pressed() {
            device.press(button)?; // "wrong": the lamp learns from it
        }
        if let Some(class) = device.tick()?.acted(lamp) {
            set_lamp(class == 1);
        }
        wait(tick_us);
    }
}
```

Everything stable in n³'s C is here. A tick also gives what each part did and the messages for the project's other devices
(`Tick::frames`, `Device::hear`), and a bundle or a snapshot that is refused says where (`Refusal`). Some experimental calls have
no safe wrapper yet: they are in `n3e::sys`, the C as its headers declare it, and `Device::as_ptr` is the device they take.

It needs a C compiler for your target and libclang on your computer (for `bindgen`). It is tested on Linux and on the BBC
micro:bit v2. n³ is unstable until 1.0: a 0.N release promises nothing to the next one, so pin the version you use.

Apache-2.0. [The guide](https://github.com/scopemachine/n3/blob/main/docs/guide.md) builds a whole project step by step;
[the project's page](https://labs.scopemachine.com/projects/n3) says what it is for;
[source, specification and issues](https://github.com/scopemachine/n3).
