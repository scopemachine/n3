use core::slice::from_raw_parts;

use crate::device::{Feedback, Input, Output};
use crate::sys::*;
use crate::{Error, Result};

const NO_DECISION: u8 = N3_NO_DECISION as u8;
/// No action this tick: an output that decides kept its decision.
pub(crate) const NOT_ACTED: i32 = i32::MIN;

/// What a view did at a tick, as n3.h lays it out: what it sent, its listening scores and alarms, its card.
pub use crate::sys::n3_report_t as ViewReport;

/// What a reader did at a tick, as n3.h lays it out: its decision, its role, what it pooled and sent, its card.
pub use crate::sys::n3_reader_report_t as ReaderReport;

/// What one view or reader of the device did at a tick.
#[derive(Clone, Copy, Debug)]
pub struct Part<'t, R> {
    /// Its sender id, unique in the project.
    pub sender: u8,
    /// Its report, or the error that refused its tick: the device's other parts went on without it.
    pub did: Result<&'t R>,
    /// The message it sent, None when it sent none.
    pub message: Option<&'t [u8]>,
}

/// What an output that acts did at a tick (arithmetic.md, 16l, "In the report").
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Acting {
    /// The value it was acted on with.
    pub value: i32,
    /// 0 while teaching, 1 acting.
    pub phase: u8,
    pub gate_open: bool,
    /// The tick heard something it could use.
    pub usable: bool,
}

/// What one input's window did (arithmetic.md, 16g).
#[derive(Clone, Copy, Debug, Default)]
pub struct WindowLine {
    pub named: bool,
    pub muted: bool,
}

/// What one tick did (arithmetic.md, 16h), read where the runtime wrote it: it borrows the device until the next one.
#[derive(Clone, Copy, Debug)]
pub struct Tick<'t> {
    night: bool,
    decisions: &'t [u8],
    readings: &'t [i32],
    acted: &'t [i32],
    feedback: &'t [u8],
    views: Parts<'t, ViewReport>,
    readers: Parts<'t, ReaderReport>,
    frames: Messages<'t>,
    heartbeats: usize,
    acting: &'t [n3_acting_report_t],
    acting_feedback: &'t [u8],
    acting_outputs: &'t [u8],
    window: Option<&'t [WindowLine]>,
}

/// The device's views, or its readers, each array a value a part.
#[derive(Clone, Copy, Debug)]
struct Parts<'t, R> {
    senders: &'t [u8],
    status: &'t [i32],
    reports: &'t [R],
    sent: Messages<'t>,
}

/// Messages by their place; one of no bytes was not sent.
#[derive(Clone, Copy, Debug)]
struct Messages<'t> {
    at: &'t [*const u8],
    lengths: &'t [usize],
}

impl<'t, R> Parts<'t, R> {
    fn each(self) -> impl Iterator<Item = Part<'t, R>> + use<'t, R> {
        (0..self.senders.len()).map(move |k| Part {
            sender: self.senders[k],
            did: Error::check(self.status[k]).map(|_| &self.reports[k]),
            message: self.sent.get(k),
        })
    }
}

impl<'t> Messages<'t> {
    fn get(self, k: usize) -> Option<&'t [u8]> {
        // SAFETY: the runtime wrote each message whole at its place, in the device's block, where it stands for 't.
        (self.lengths[k] != 0).then(|| unsafe { from_raw_parts(self.at[k], self.lengths[k]) })
    }

    fn each(self, first: usize) -> impl Iterator<Item = &'t [u8]> + use<'t> {
        (first..self.at.len()).filter_map(move |k| self.get(k))
    }
}

/// An array of a report at the count the report gives; empty, whatever the pointer, when it counts none.
///
/// # Safety
/// `at` holds `n` values that stand, unwritten, for 't.
unsafe fn row<'t, T>(at: *const T, n: usize) -> &'t [T] {
    if n == 0 {
        return &[];
    }
    // SAFETY: as the caller promises.
    unsafe { from_raw_parts(at, n) }
}

impl<'t> Tick<'t> {
    /// # Safety
    /// `report` and `acting` are what the runtime wrote of one tick, of a device that takes no other for 't.
    pub(crate) unsafe fn new(
        report: &'t n3_device_report_t,
        acting: n3_device_acting_report_t,
        acted: &'t [i32],
        window: Option<&'t [WindowLine]>,
    ) -> Self {
        let (views, readers) = (report.n_views as usize, report.n_readers as usize);
        let (inputs, outputs) = (report.n_inputs as usize, report.n_outputs as usize);
        let (sources, frames) = (report.n_feedback as usize, report.n_frames as usize);
        // SAFETY: each array has the length its count in the report gives (n3.h); what was sent has a slot for each view and
        // reader, in that order.
        unsafe {
            let (sent, lengths) = (row(report.sent, views + readers), row(report.sent_len, views + readers));
            Self {
                night: report.night != 0,
                decisions: row(report.decisions, outputs),
                readings: row(report.readings, inputs),
                acted: &acted[..outputs],
                feedback: row(report.feedback, sources),
                views: Parts {
                    senders: row(report.view_sender, views),
                    status: row(report.view_status, views),
                    reports: row(report.views, views),
                    sent: Messages { at: &sent[..views], lengths: &lengths[..views] },
                },
                readers: Parts {
                    senders: row(report.reader_sender, readers),
                    status: row(report.reader_status, readers),
                    reports: row(report.readers, readers),
                    sent: Messages { at: &sent[views..], lengths: &lengths[views..] },
                },
                frames: Messages { at: row(report.frames, frames), lengths: row(report.frame_len, frames) },
                heartbeats: report.n_beats as usize,
                acting: row(acting.acting, outputs),
                acting_feedback: row(acting.feedback, sources),
                acting_outputs: row(acting.outputs, outputs),
                window,
            }
        }
    }

    /// The output's reader's decision this tick, None when it made none.
    pub fn decision(&self, output: Output) -> Option<u8> {
        decided(self.decisions[output.0])
    }

    /// The new decision the output acted on this tick, None when it kept the one it had (or when it acts: `value`).
    pub fn acted(&self, output: Output) -> Option<u8> {
        u8::try_from(self.acted[output.0]).ok().and_then(decided)
    }

    /// What the output acted on this tick: a new decision, or an acting output's value (arithmetic.md, 16l); None when
    /// it kept its decision.
    pub fn value(&self, output: Output) -> Option<i32> {
        (self.acted[output.0] != NOT_ACTED).then_some(self.acted[output.0])
    }

    /// The reading the input gave this tick; 0 for a frame input.
    pub fn reading(&self, input: Input) -> i32 {
        self.readings[input.0]
    }

    /// What the device sent this tick, in order: its views' messages, its readers' and the heartbeat's. How it travels is
    /// the firmware's: another device of the project takes each with `Device::hear`.
    pub fn frames(&self) -> impl Iterator<Item = &'t [u8]> + use<'t> {
        self.frames.each(0)
    }

    /// The last of `frames`, the heartbeat's; none when none was due.
    pub fn heartbeat(&self) -> impl Iterator<Item = &'t [u8]> + use<'t> {
        self.frames.each(self.frames.at.len() - self.heartbeats)
    }

    /// What each view of the device did, in ascending sender id.
    pub fn views(&self) -> impl Iterator<Item = Part<'t, ViewReport>> + use<'t> {
        self.views.each()
    }

    /// What each reader of the device did, in ascending sender id.
    pub fn readers(&self) -> impl Iterator<Item = Part<'t, ReaderReport>> + use<'t> {
        self.readers.each()
    }

    /// A press of the source was taken before the tick.
    pub fn pressed(&self, source: Feedback) -> bool {
        marked(self.feedback, source.0, N3_TOOK_PRESS)
    }

    /// The press changed its output's readout: the decision was a mistake.
    pub fn learnt(&self, source: Feedback) -> bool {
        marked(self.feedback, source.0, N3_TOOK_LEARNT)
    }

    /// A reset of the source was taken before the tick.
    pub fn reset(&self, source: Feedback) -> bool {
        marked(self.feedback, source.0, N3_TOOK_RESET)
    }

    /// A forget of the source was taken before the tick.
    pub fn forgot(&self, source: Feedback) -> bool {
        marked(self.feedback, source.0, N3_TOOK_FORGET)
    }

    /// The source's target was taken before the tick: a row while teaching, a step at once while acting. `@experimental` (16l).
    pub fn target_taken(&self, source: Feedback) -> bool {
        marked(self.acting_feedback, source.0, N3_TOOK_TARGET)
    }

    /// The source's side was taken before the tick. `@experimental` (16l).
    pub fn side_taken(&self, source: Feedback) -> bool {
        marked(self.acting_feedback, source.0, N3_TOOK_SIDE)
    }

    /// The output's teaching ended before the tick. `@experimental` (16l).
    pub fn taught(&self, output: Output) -> bool {
        marked(self.acting_outputs, output.0, N3_OUTPUT_TAUGHT)
    }

    /// The output's reference began before the tick. `@experimental` (16l).
    pub fn referenced(&self, output: Output) -> bool {
        marked(self.acting_outputs, output.0, N3_OUTPUT_REFERENCED)
    }

    /// A reward moved the output before the tick: a verdict, or a moment judged. `@experimental` (16h, 16n).
    pub fn judged(&self, output: Output) -> bool {
        marked(self.acting_outputs, output.0, N3_OUTPUT_JUDGED)
    }

    /// What the output did at the tick, None for an output that decides. `@experimental` (16l).
    pub fn acting(&self, output: Output) -> Option<Acting> {
        marked(self.acting_outputs, output.0, N3_OUTPUT_ACTS).then(|| {
            let a = &self.acting[output.0];
            Acting { value: a.value, phase: a.phase, gate_open: a.gate_open != 0, usable: a.usable != 0 }
        })
    }

    /// A night ran before the tick.
    pub fn night(&self) -> bool {
        self.night
    }

    /// A window closed after health observed this tick. `@experimental` (16g).
    pub fn window_closed(&self) -> bool {
        self.window.is_some()
    }

    /// The closed window's per-input lines, if it closed this tick. `@experimental` (16g).
    pub fn window(&self) -> Option<&[WindowLine]> {
        self.window
    }
}

/// The bit of one source's or output's byte.
fn marked(bytes: &[u8], at: usize, bit: i32) -> bool {
    bytes[at] & bit as u8 != 0
}

fn decided(decision: u8) -> Option<u8> {
    (decision != NO_DECISION).then_some(decision)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A part whose tick was refused says so in its place, and the others stand (arithmetic.md, 16h).
    #[test]
    fn a_refused_part_gives_its_error_and_the_others_their_report() {
        // SAFETY: plain C data whose all-zero value is valid.
        let reports = [unsafe { core::mem::zeroed::<ViewReport>() }; 2];
        let message = [7u8; 3];
        let views = Parts {
            senders: &[2, 9],
            status: &[N3_ERR_FRONT, N3_OK],
            reports: &reports,
            sent: Messages { at: &[core::ptr::null(), message.as_ptr()], lengths: &[0, 3] },
        };
        let mut each = views.each();
        let (refused, well) = (each.next().unwrap(), each.next().unwrap());
        assert_eq!((refused.sender, refused.did.err(), refused.message), (2, Some(Error::Front), None));
        assert_eq!((well.sender, well.did.err(), well.message), (9, None, Some(&message[..])));
        assert!(each.next().is_none());
    }
}
