use core::ffi::c_void;
use core::marker::PhantomData;
use core::ptr::{addr_of, addr_of_mut, NonNull};
use core::slice::{from_raw_parts, from_raw_parts_mut};

use crate::sys::*;

use crate::front::cores;
use crate::{Bundle, Error, Result};

const NAMES: usize = N3_DEVICE_MAX_NAMES as usize;
const NAME_BYTES: usize = N3_DEVICE_NAME_BYTES as usize;
const NO_DECISION: u8 = N3_NO_DECISION as u8;
const NOT_ACTED: i32 = i32::MIN; /* no action this tick: an output that decides kept its decision */

/// What a device's loop reports into: a tick's report and the readings and actions it is wired to, at the format's
/// maxima. The device itself lives in the block its bundle needs (`Device::needs`, deployment.md, "A device's
/// block"). The caller owns both, statics on a board, so nothing this size moves; a device borrows them while open.
pub struct DeviceRoom {
    report: n3_device_report_t,
    readings: [i32; NAMES],
    acted: [i32; NAMES],
    window: [WindowLine; NAMES],
}

impl DeviceRoom {
    pub const fn new() -> Self {
        // SAFETY: plain C data whose all-zero value is valid: integers, arrays, NULL pointers and no callbacks.
        unsafe { core::mem::zeroed() }
    }
}

impl Default for DeviceRoom {
    fn default() -> Self {
        Self::new()
    }
}

/// What a snapshot holds (arithmetic.md, 16i): a copy, the readers alone, for another unit of the bundle, or the
/// local snapshot, the readers and the days, for this unit's own restart.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Scope {
    Copy = N3_SNAPSHOT_COPY as isize,
    Local = N3_SNAPSHOT_LOCAL as isize,
}

/// An input of the device, wired to a reading the caller sets before each tick.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Input(usize);

/// An output of the device: its reader's decisions.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Output(usize);

/// A feedback source of the kind its bundle gives it (bundle.md, 17): a press corrects its output's last decision, or,
/// from a source that comes late, the one that stood out most in that time (arithmetic.md, 16e); a target says what an
/// acting output's value should be now, a side which way it erred.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Feedback(usize);

/// Something the device does that it may come to feel (`@experimental`; critics/reward.md, 2).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Act(usize);

/// What the device feels about an output, judged by its critic (`@experimental`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Reward(usize);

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

/// What one tick did (arithmetic.md, 16h), read where the runtime wrote it: it borrows the device until the next one.
#[derive(Clone, Copy, Debug)]
pub struct Tick<'t> {
    decisions: &'t [u8],
    acted: &'t [i32],
    feedback: &'t [u8],
    acting: &'t [n3_acting_report_t],
    acting_feedback: &'t [u8],
    acting_outputs: &'t [u8],
    night: bool,
    window_closed: bool,
    window: &'t [WindowLine],
}

/// What one input's window did (arithmetic.md, 16g).
#[derive(Clone, Copy, Debug, Default)]
pub struct WindowLine {
    pub named: bool,
    pub muted: bool,
}

impl Tick<'_> {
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

    /// A press of the source was taken before the tick.
    pub fn pressed(&self, source: Feedback) -> bool {
        marked(self.feedback, source.0, N3_TOOK_PRESS)
    }

    /// The press changed its output's readout: the decision was a mistake.
    pub fn learnt(&self, source: Feedback) -> bool {
        marked(self.feedback, source.0, N3_TOOK_LEARNT)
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
        self.window_closed
    }

    /// The closed window's per-input lines, if it closed this tick. `@experimental` (16g).
    pub fn window(&self) -> Option<&[WindowLine]> {
        self.window_closed.then_some(self.window)
    }
}

/// The bit of one source's or output's byte.
fn marked(bytes: &[u8], at: usize, bit: i32) -> bool {
    bytes[at] & bit as u8 != 0
}

fn decided(decision: u8) -> Option<u8> {
    (decision != NO_DECISION).then_some(decision)
}

/// A device's loop opened from its device bundle (bundle.md, 17), as Python's DeviceLoop: its inputs read what the
/// caller sets, its outputs act on its readers' decisions, its feedback sources take presses.
pub struct Device<'a, 'r> {
    device: NonNull<n3_device_t>,
    room: NonNull<DeviceRoom>,
    _borrows: PhantomData<(&'a [u8], &'a mut [u64], &'r mut DeviceRoom)>,
}

impl<'a, 'r> Device<'a, 'r> {
    /// The bytes of block a device bundle needs, as the C runtime lays it out. `Error::Bundle` for a bundle that
    /// cannot run, `Error::Unsupported` beyond the format's 255 nights, or health's sizes (bundle.md, 17).
    pub fn needs(bundle: Bundle<'_>) -> Result<usize> {
        let bytes = bundle.bytes();
        let mut needs = 0usize;
        // SAFETY: the bundle's bytes are read within their length; `needs` is written once.
        Error::check(unsafe {
            n3_device_needs(bytes.as_ptr(), bytes.len(), cores(), &mut needs, core::ptr::null_mut())
        })?;
        Ok(needs)
    }

    /// Opens the bundle in `block` (at least `needs` bytes; a `[u64]` is aligned to 8). `Error::Buffer` for a block
    /// that is short, `Error::Bundle` for a bundle that cannot run; then nothing was written.
    pub fn open(block: &'a mut [u64], bundle: Bundle<'a>, room: &'r mut DeviceRoom) -> Result<Self> {
        let bytes = bundle.bytes();
        let mut device: *mut n3_device_t = core::ptr::null_mut();
        // SAFETY: the block and the bundle are borrowed for 'a, as long as the device.
        let code = unsafe {
            n3_device_open(
                block.as_mut_ptr().cast(),
                core::mem::size_of_val(block),
                bytes.as_ptr(),
                bytes.len(),
                cores(),
                &mut device,
                core::ptr::null_mut(),
            )
        };
        Error::check(code)?;
        let device = NonNull::new(device).ok_or(Error::State)?;
        Ok(Self { device, room: NonNull::from(room), _borrows: PhantomData })
    }

    fn device(&mut self) -> *mut n3_device_t {
        self.device.as_ptr()
    }

    fn device_ref(&self) -> *const n3_device_t {
        self.device.as_ptr()
    }

    /// Wires `name` to a reading set by `set`; 0 until set. `Error::Missing` for a name the device does not have,
    /// `Error::Argument` for a frame input (wire it with `frame`).
    pub fn input(&mut self, name: &str) -> Result<Input> {
        let name = c_name(name)?;
        let device = self.device();
        // SAFETY: an opened device; the name is NUL-terminated.
        let k = Error::check(unsafe { n3_device_input_index(device, name.as_ptr().cast()) })? as usize;
        // SAFETY: k is an input of the device (below N3_DEVICE_MAX_NAMES), its reading a field of the room.
        let reading = unsafe { addr_of_mut!((*self.room.as_ptr()).readings[k]) };
        Error::check(unsafe { n3_device_input(device, name.as_ptr().cast(), Some(read_reading), reading.cast()) })?;
        Ok(Input(k))
    }

    /// Wires a frame input (`@experimental`) `name` to `fill`, which fills the frame's bytes (`&mut [u8]` of the input's shape) at each
    /// tick. The closure must outlive the device. `Error::Missing` for a name the device does not have,
    /// `Error::Argument` for a reading input (wire it with `input`).
    pub fn frame<F: FnMut(&mut [u8])>(&mut self, name: &str, fill: &mut F) -> Result<Input> {
        let name = c_name(name)?;
        let device = self.device();
        // SAFETY: an opened device; the name is NUL-terminated.
        let k = Error::check(unsafe { n3_device_input_index(device, name.as_ptr().cast()) })? as usize;
        let context = fill as *mut F as *mut c_void;
        // SAFETY: an opened device; the closure the context names must outlive it, as a C caller's context (n3.h).
        Error::check(unsafe { n3_device_frame(device, name.as_ptr().cast(), Some(fill_trampoline::<F>), context) })?;
        Ok(Input(k))
    }

    /// An input's kind and shape (bundle.md, 17): 0 a reading of shape [1, 1, 1], 1 a frame of its shape. A firmware
    /// or binding asks rather than reading the device. `@experimental`, with frame inputs.
    pub fn input_shape(&self, input: Input) -> Result<(u8, [u16; 3])> {
        let mut shape = [0u16; 3];
        // SAFETY: an opened device; the shape is written within 3 elements.
        let kind =
            Error::check(unsafe { n3_device_input_shape(self.device_ref(), input.0 as u8, shape.as_mut_ptr()) })?;
        Ok((kind as u8, shape))
    }

    /// `Error::Missing` for a name the device does not have.
    pub fn output(&mut self, name: &str) -> Result<Output> {
        let name = c_name(name)?;
        let device = self.device();
        // SAFETY: an opened device; the name is NUL-terminated.
        let k = Error::check(unsafe { n3_device_output_index(device, name.as_ptr().cast()) })? as usize;
        // SAFETY: k is an output of the device, its action a field of the room.
        let acted = unsafe { addr_of_mut!((*self.room.as_ptr()).acted[k]) };
        Error::check(unsafe { n3_device_output(device, name.as_ptr().cast(), Some(act_decision), acted.cast()) })?;
        Ok(Output(k))
    }

    /// `Error::Missing` for a name the device does not have.
    pub fn feedback(&mut self, name: &str) -> Result<Feedback> {
        let name = c_name(name)?;
        // SAFETY: an opened device; the name is NUL-terminated.
        Error::check(unsafe { n3_device_feedback(self.device(), name.as_ptr().cast()) }).map(|k| Feedback(k as usize))
    }

    /// An act by its name (`@experimental`). `Error::Missing` for one no reward of the device has.
    pub fn act_index(&self, name: &str) -> Result<Act> {
        let name = c_name(name)?;
        // SAFETY: an opened device; the name is NUL-terminated.
        Error::check(unsafe { n3_device_act_index(self.device_ref(), name.as_ptr().cast()) }).map(|k| Act(k as usize))
    }

    /// A reward by its name (`@experimental`). `Error::Missing` for one the device does not have.
    pub fn reward_index(&self, name: &str) -> Result<Reward> {
        let name = c_name(name)?;
        // SAFETY: an opened device; the name is NUL-terminated.
        Error::check(unsafe { n3_device_reward_index(self.device_ref(), name.as_ptr().cast()) })
            .map(|k| Reward(k as usize))
    }

    /// The device did the act once (`@experimental`), its object where a higher value of the output would have done more of
    /// it (+1), a lower one (-1), or not known (0). Every call before a tick counts, the first 255 of an act.
    pub fn did(&mut self, act: Act, toward: i32) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_did(self.device(), act.0 as i32, toward) }).map(drop)
    }

    /// The device felt something good (above 0) or bad (below 0), -255 to 255 (`@experimental`): what comes before a tick
    /// adds up. `Error::Argument` beyond.
    pub fn reward(&mut self, reward: Reward, felt: i32) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_reward(self.device(), reward.0 as i32, felt) }).map(drop)
    }

    /// What became of the last decision of an output that decides and has a reward (`@experimental`; arithmetic.md, 16n): the
    /// class that was done in its place, or None for nothing, as it was busy with what it chose before. The last before a
    /// tick counts. `Error::Argument` for another output or a class it does not have.
    pub fn done(&mut self, output: Output, instead: Option<u8>) -> Result<()> {
        let done = instead.unwrap_or(N3_NO_DECISION as u8);
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_done(self.device(), output.0 as i32, done) }).map(drop)
    }

    /// What another class would have brought in all, -1023 to 1023, where it last chose something it carried out
    /// (`@experimental`; 16n): taught nothing once that choice's window ended. The last before a tick counts.
    pub fn would(&mut self, output: Output, instead: u8, amount: i32) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_would(self.device(), output.0 as i32, instead, amount) }).map(drop)
    }

    /// The tick its bundle was built for (bundle.md, 17), in microseconds: the pace the firmware keeps.
    pub fn tick_us(&self) -> u32 {
        // SAFETY: an opened device.
        unsafe { n3_device_tick_us(self.device_ref()) }
    }

    /// The reading the input gives at the next tick.
    pub fn set(&mut self, input: Input, reading: i32) {
        // SAFETY: the input's index is the device's, below N3_DEVICE_MAX_NAMES.
        unsafe { (*self.room.as_ptr()).readings[input.0] = reading };
    }

    /// A press of the source, taken at the next tick: it names the class its bundle gives it, or says "wrong" to an
    /// output of two classes (16h).
    pub fn press(&mut self, source: Feedback) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_press(self.device(), source.0 as i32) }).map(drop)
    }

    /// A radio message another device of the project sent (`@experimental`, 16h): the parts that hear its sender hear
    /// it at the next tick. False when nobody here hears it.
    pub fn hear(&mut self, message: &[u8]) -> Result<bool> {
        // SAFETY: an opened device; the runtime copies what it keeps of the message before it returns.
        match Error::check(unsafe { n3_device_hear(self.device(), message.as_ptr(), message.len()) }) {
            Err(Error::Ignored) => Ok(false),
            other => other.map(|_| true),
        }
    }

    /// A forget: the source's output's reader goes back to its bundle's readout at the next tick (16h).
    pub fn forget(&mut self, source: Feedback) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_forget(self.device(), source.0 as i32) }).map(drop)
    }

    /// A target source's target (`@experimental`), "the value should be this now", taken at the next tick (16h, 16l). `Error::Argument`
    /// for a source of another kind or a value outside its output's range.
    pub fn target(&mut self, source: Feedback, value: i32) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_target(self.device(), source.0 as i32, value) }).map(drop)
    }

    /// A side source's side (`@experimental`): +1 its output erred high, -1 low, taken at the next tick. `Error::Argument` otherwise.
    pub fn side(&mut self, source: Feedback, side: i32) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_side(self.device(), source.0 as i32, side) }).map(drop)
    }

    /// Ends an acting output's teaching at the next tick (`@experimental`, 16l). `Error::Missing` for a name the device does not have,
    /// `Error::Argument` for an output that decides.
    pub fn taught(&mut self, output: &str) -> Result<()> {
        let name = c_name(output)?;
        // SAFETY: an opened device; the name is NUL-terminated.
        Error::check(unsafe { n3_device_taught(self.device(), name.as_ptr().cast()) }).map(drop)
    }

    /// The unit's own reference for an acting output, from the next tick (`@experimental`): it was given a copy (16i, 16l).
    pub fn reference(&mut self, output: &str) -> Result<()> {
        let name = c_name(output)?;
        // SAFETY: an opened device; the name is NUL-terminated.
        Error::check(unsafe { n3_device_reference(self.device(), name.as_ptr().cast()) }).map(drop)
    }

    /// A snapshot call: into `out`, or its length probed when `out` is None.
    fn written(&self, scope: Scope, out: Option<&mut [u8]>) -> Result<usize> {
        let mut written = 0usize;
        let (at, len) = out.map_or((core::ptr::null_mut(), 0), |o| (o.as_mut_ptr(), o.len()));
        // SAFETY: an opened device; the runtime writes within `len` bytes of `at`, or probes with NULL.
        Error::check(unsafe { n3_device_snapshot(self.device_ref(), scope as u8, at, len, &mut written) })?;
        Ok(written)
    }

    /// The length of a snapshot of the given scope now (16i).
    pub fn snapshot_len(&self, scope: Scope) -> Result<usize> {
        self.written(scope, None)
    }

    /// A snapshot of the given scope (16i, decision 69), written into `out`: what the device learnt, and for the
    /// local scope its days. `Error::Argument` when `out` is shorter than `snapshot_len`.
    pub fn snapshot(&self, scope: Scope, out: &mut [u8]) -> Result<usize> {
        self.written(scope, Some(out))
    }

    /// Takes a snapshot of either scope back whole (16i): `Error::Bundle` for a damaged one, another bundle's or
    /// another version's, and then nothing changes. After a copy, the firmware asks a reference of each output
    /// that acts.
    pub fn load(&mut self, snapshot: &[u8]) -> Result<()> {
        // SAFETY: an opened device; the runtime reads within the snapshot's length.
        Error::check(unsafe { n3_device_load(self.device(), snapshot.as_ptr(), snapshot.len(), core::ptr::null_mut()) })
            .map(drop)
    }

    /// One tick. `Error::State` while an input is not wired.
    pub fn tick(&mut self) -> Result<Tick<'_>> {
        let room = self.room.as_ptr();
        // SAFETY: the room's fields, apart; the C runtime acts through the contexts the room's own fields gave. The
        // report's arrays lie in the block, each at the count the report gives, until the next tick, which the
        // result's borrow of the device keeps from starting.
        unsafe {
            (*room).acted = [NOT_ACTED; NAMES];
            Error::check(n3_device_tick(
                self.device.as_ptr(),
                addr_of_mut!((*room).report),
                core::mem::size_of::<n3_device_report_t>(),
            ))?;
            let report = &*addr_of!((*room).report);
            let (outputs, sources) = (report.n_outputs as usize, report.n_feedback as usize);
            // The experimental parts of the tick (16g, 16l), read after it until the next one (16h, decision 75).
            let mut acting: n3_device_acting_report_t = core::mem::zeroed();
            Error::check(n3_device_acting(self.device.as_ptr(), &mut acting))?;
            let mut window_c: n3_health_window_t = core::mem::zeroed();
            let closed = Error::check(n3_device_window(self.device.as_ptr(), &mut window_c))? == 1;
            // A window that closed has its lines in the block, `n_inputs` of them; otherwise the pointer is NULL.
            let heard: &[n3_health_window_line_t] =
                if closed { from_raw_parts(window_c.inputs, window_c.n_inputs as usize) } else { &[] };
            let window = &mut (&mut (*room).window)[..heard.len()];
            for (line, heard) in window.iter_mut().zip(heard) {
                *line = WindowLine {
                    named: heard.flags & (N3_HEALTH_WINDOW_NAMED as u8) != 0,
                    muted: heard.flags & (N3_HEALTH_WINDOW_MUTED as u8) != 0,
                };
            }
            Ok(Tick {
                decisions: from_raw_parts(report.decisions, outputs),
                acted: &(&(*room).acted)[..outputs],
                feedback: from_raw_parts(report.feedback, sources),
                acting: from_raw_parts(acting.acting, outputs),
                acting_feedback: from_raw_parts(acting.feedback, sources),
                acting_outputs: from_raw_parts(acting.outputs, outputs),
                night: report.night != 0,
                window_closed: closed,
                window,
            })
        }
    }

    /// Whether the next tick reads this input, or its sensor has nothing new by then (arithmetic.md, 16j): for a sensor that
    /// must be started before the tick that takes it.
    pub fn will_read(&self, input: Input) -> Result<bool> {
        // SAFETY: an opened device; the runtime refuses an index outside its inputs.
        Error::check(unsafe { n3_device_will_read(self.device_ref(), input.0 as u8) }).map(|will| will == 1)
    }

    /// `n` ticks were skipped (16d): true when a heartbeat is due at the next tick.
    pub fn missed(&mut self, n: u32) -> Result<bool> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_missed(self.device(), n) }).map(|due| due == 1)
    }
}

/// A name as the C runtime reads it, NUL-terminated; `Error::Missing` for one no device has (bundle.md, 17).
fn c_name(name: &str) -> Result<[u8; NAME_BYTES + 1]> {
    let mut out = [0u8; NAME_BYTES + 1];
    if name.is_empty() || name.len() >= NAME_BYTES || name.contains('\0') {
        return Err(Error::Missing);
    }
    out[..name.len()].copy_from_slice(name.as_bytes());
    Ok(out)
}

unsafe extern "C" fn read_reading(context: *mut c_void) -> i32 {
    // SAFETY: wired by Device::input to one of its room's readings.
    unsafe { *context.cast::<i32>() }
}

unsafe extern "C" fn fill_trampoline<F: FnMut(&mut [u8])>(context: *mut c_void, frame: *mut u8, bytes: usize) {
    // SAFETY: wired by Device::frame to the closure its context names, over the device's frame region.
    unsafe {
        let fill = &mut *context.cast::<F>();
        fill(from_raw_parts_mut(frame, bytes));
    }
}

unsafe extern "C" fn act_decision(context: *mut c_void, value: i32) {
    // SAFETY: wired by Device::output to one of its room's actions.
    unsafe { *context.cast::<i32>() = value };
}
