//! Vector cases through n3, with no allocation, so a board runs them as the host does. A plug-in's case (front.md, 5
//! and 6): its inputs, run in order from one fresh state, give its units bit for bit.
#![no_std]

use n3::{Error, Front, Room, Run};

/// Where a case failed.
#[derive(Debug, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub enum Failure {
    /// Refused before its first step: its plug-in, its blob or the room to run it.
    Open(Error),
    /// The inputs or the units are not whole steps of what the front declared.
    Shape,
    Run {
        step: usize,
        error: Error,
    },
    Differ {
        step: usize,
    },
}

/// How long a case's steps took, in the units of the caller's clock, read just before and after each step.
#[derive(Debug, PartialEq, Eq)]
pub struct Timing {
    pub steps: usize,
    pub worst: u32,
    pub total: u64,
}

/// Runs a case's inputs through its front and compares every unit; `units` holds every step's units as
/// little-endian int32, stepped in `room`. `now` is a clock that may wrap (a board's cycle counter), or `|| 0` when time does not matter.
pub fn plugin_case(
    front: &Front,
    room: &mut Room,
    inputs: &[u8],
    units: &[u8],
    mut now: impl FnMut() -> u32,
) -> Result<Timing, Failure> {
    let (input_bytes, unit_bytes) = (front.input_bytes(), 4 * front.units());
    if input_bytes == 0
        || !inputs.len().is_multiple_of(input_bytes)
        || units.len() != inputs.len() / input_bytes * unit_bytes
    {
        return Err(Failure::Shape);
    }
    let mut run = Run::new(front, room).map_err(Failure::Open)?;
    let mut timing = Timing { steps: inputs.len() / input_bytes, worst: 0, total: 0 };
    for (step, (input, expected)) in inputs.chunks_exact(input_bytes).zip(units.chunks_exact(unit_bytes)).enumerate() {
        let started = now();
        let result = run.step(input);
        let took = now().wrapping_sub(started);
        timing.worst = timing.worst.max(took);
        timing.total += u64::from(took);
        let got = result.map_err(|error| Failure::Run { step, error })?;
        if !expected.as_chunks::<4>().0.iter().map(|&b| i32::from_le_bytes(b)).eq(got.iter().copied()) {
            return Err(Failure::Differ { step });
        }
    }
    Ok(timing)
}
