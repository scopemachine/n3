//! n³'s conformance on the BBC micro:bit v2: every public struct as the board's C compiler lays it out against the
//! binding, then every case of the embedded vector sets read from flash, each step timed with the cycle counter.
//! Lines start with "n3-conformance:", as on the ESP boards; the run ends in a semihosting exit code for probe-rs.
#![no_std]
#![no_main]

use core::ptr::addr_of;

use cortex_m::peripheral::DWT;
use cortex_m_rt::entry;
use cortex_m_semihosting::debug::{self, EXIT_FAILURE, EXIT_SUCCESS};
use defmt::println;
use defmt_rtt as _;
use n3::{Front, Plugins, Room};
use n3_check::{plugin_case, Failure};
use n3_sys::layout;
use panic_probe as _;

mod cases {
    include!(concat!(env!("OUT_DIR"), "/cases.rs"));
}

const CPU_MHZ: u32 = 64; // the nRF52833's core clock
const RAM_ORIGIN: usize = 0x2000_0000;
const PAINT: u32 = 0xA5A5_A5A5;
const MARGIN: usize = 512; // left unpainted below the stack pointer: the painter's own frame
const REPORTED: [&str; 6] =
    ["n3_device_t", "n3_device_kept_t", "n3_node_state_t", "n3_reader_state_t", "n3_natural_t", "n3_health_t"];

extern "C" {
    static __sdata: u32;
    static __ebss: u32;
    static _stack_start: u32;
}

#[entry]
fn main() -> ! {
    let low = paint_stack();
    let mut core = cortex_m::Peripherals::take().unwrap();
    core.DCB.enable_trace();
    core.DWT.enable_cycle_counter();
    println!("n3-conformance: start, {=usize} cases", cases::CASES.len());

    let layout_ok = layouts_hold();
    let plugins = Plugins::standard();
    let room = cortex_m::singleton!(: Room = Room::new()).unwrap();
    let mut passed = 0;
    for case in cases::CASES.iter() {
        let outcome = plugins
            .find(case.plugin, case.version)
            .and_then(|plugin| Front::open(plugin, case.blob))
            .map_err(Failure::Open)
            .and_then(|front| plugin_case(&front, room, case.inputs, case.units, DWT::cycle_count));
        match outcome {
            Ok(t) => {
                passed += 1;
                let mean = (t.total / t.steps as u64) as u32;
                println!(
                    "n3-conformance: {=str}/{=str} PASS, {=usize} steps, worst {=u32} cycles ({=u32} us), mean {=u32} us",
                    case.set, case.name, t.steps, t.worst, t.worst / CPU_MHZ, mean / CPU_MHZ
                );
            }
            Err(failure) => println!("n3-conformance: {=str}/{=str} FAIL, {}", case.set, case.name, failure),
        }
    }

    let static_ram = addr_of!(__ebss) as usize - addr_of!(__sdata) as usize;
    println!(
        "n3-conformance: done, {=usize} of {=usize} cases passed, layout {=str}; static RAM {=usize} bytes, stack {=usize} bytes at most",
        passed,
        cases::CASES.len(),
        if layout_ok { "PASS" } else { "FAIL" },
        static_ram,
        stack_used(low)
    );
    debug::exit(if layout_ok && passed == cases::CASES.len() { EXIT_SUCCESS } else { EXIT_FAILURE });
    loop {
        cortex_m::asm::wfi();
    }
}

/// Every public struct's size and alignment as this board's C compiler gives them, against the binding's.
fn layouts_hold() -> bool {
    let compiled = layout::compiled();
    let mut wrong = 0;
    for ((name, rust), c) in layout::NAMES.iter().zip(layout::RUST.iter()).zip(compiled.iter()) {
        if rust != c {
            wrong += 1;
            println!(
                "n3-conformance: layout {=str}: Rust {=usize} {=usize}, C {=usize} {=usize}",
                name, rust[0], rust[1], c[0], c[1]
            );
        }
        if REPORTED.contains(name) {
            println!("n3-conformance: size {=str} {=usize} bytes", name, c[0]);
        }
    }
    println!(
        "n3-conformance: layout {=usize} of {=usize} structs agree",
        layout::NAMES.len() - wrong,
        layout::NAMES.len()
    );
    wrong == 0
}

/// Fills the free stack below the stack pointer with a pattern; returns where the free stack starts. flip-link puts
/// the stack below .data and .bss, the usual layout above them.
fn paint_stack() -> usize {
    let sp = cortex_m::register::msp::read() as usize;
    let ebss = addr_of!(__ebss) as usize;
    let low = if ebss < sp { ebss } else { RAM_ORIGIN };
    let mut at = (low + 3) & !3;
    while at < sp - MARGIN {
        // SAFETY: free RAM between the static data or RAM's start and the live stack.
        unsafe { (at as *mut u32).write_volatile(PAINT) };
        at += 4;
    }
    low
}

/// The deepest the stack reached: from its top down to the first word that is no longer the pattern.
fn stack_used(low: usize) -> usize {
    let top = addr_of!(_stack_start) as usize;
    let mut at = (low + 3) & !3;
    // SAFETY: the words paint_stack wrote, below the stack's top.
    while at < top && unsafe { (at as *const u32).read_volatile() } == PAINT {
        at += 4;
    }
    top - at
}
