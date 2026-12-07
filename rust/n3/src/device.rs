use core::ffi::c_void;
use core::marker::PhantomData;
use core::ptr::{addr_of, addr_of_mut, null_mut, NonNull};

use n3_sys::*;

use crate::{Bundle, Error, Plugins, Result};

const NAMES: usize = N3_DEVICE_MAX_NAMES as usize;
const NAME_BYTES: usize = N3_DEVICE_NAME_BYTES as usize;
const NO_DECISION: u8 = N3_NO_DECISION as u8;
const NOT_ACTED: i32 = i32::MIN; /* no action this tick: an output that decides kept its decision */
const NOT_KEPT: u8 = 255; /* n3_device_t's reader_acting for a reader that does not act */

/// What a device's loop runs in: the device, a tick's report and the readings and actions it is wired to. Its size
/// follows the limits n³ was compiled with (deployment.md, "A device's limits"). The caller owns it, a static on a
/// board, so nothing this size moves; a device borrows it while open.
pub struct DeviceRoom {
    device: n3_device_t,
    report: n3_device_report_t,
    readings: [i32; NAMES],
    acted: [i32; NAMES],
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

/// What a device keeps across restarts, its natural readers' statistics and its acting readers' rows (arithmetic.md,
/// 16i and 16l): needed by a device with either alone.
pub struct Kept(n3_device_kept_t);

impl Kept {
    pub const fn new() -> Self {
        // SAFETY: plain C data whose all-zero value is valid.
        Self(unsafe { core::mem::zeroed() })
    }
}

impl Default for Kept {
    fn default() -> Self {
        Self::new()
    }
}

/// An input of the device, wired to a reading the caller sets before each tick.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Input(usize);

/// An output of the device: its reader's decisions.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Output(usize);

/// A feedback source of the kind its bundle gives it (bundle.md, 17): a press corrects its output's last decision, a
/// target says what an acting output's value should be now, a side which way it erred.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Feedback(usize);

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

/// What one tick did (arithmetic.md, 16h).
#[derive(Clone, Copy, Debug)]
pub struct Tick {
    decisions: [u8; NAMES],
    acted: [i32; NAMES],
    acting: [Acting; NAMES],
    acts: u16,
    presses: u16,
    learnt: u16,
    targets: u16,
    sides: u16,
    taught: u16,
    referenced: u16,
    night: bool,
}

impl Tick {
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
        self.presses >> source.0 & 1 != 0
    }

    /// The press changed its output's readout: the decision was a mistake.
    pub fn learnt(&self, source: Feedback) -> bool {
        self.learnt >> source.0 & 1 != 0
    }

    /// The source's target was taken before the tick (kept as a row when that tick was usable).
    pub fn target_taken(&self, source: Feedback) -> bool {
        self.targets >> source.0 & 1 != 0
    }

    /// The source's side was taken before the tick.
    pub fn side_taken(&self, source: Feedback) -> bool {
        self.sides >> source.0 & 1 != 0
    }

    /// The output's teaching ended before the tick.
    pub fn taught(&self, output: Output) -> bool {
        self.taught >> output.0 & 1 != 0
    }

    /// The output's reference day began before the tick.
    pub fn referenced(&self, output: Output) -> bool {
        self.referenced >> output.0 & 1 != 0
    }

    /// What the output did at the tick, None for an output that decides.
    pub fn acting(&self, output: Output) -> Option<Acting> {
        (self.acts >> output.0 & 1 != 0).then_some(self.acting[output.0])
    }

    /// A night ran before the tick.
    pub fn night(&self) -> bool {
        self.night
    }
}

fn decided(decision: u8) -> Option<u8> {
    (decision != NO_DECISION).then_some(decision)
}

/// A device's loop opened from its device bundle (bundle.md, 17), as Python's DeviceLoop: its inputs read what the
/// caller sets, its outputs act on its readers' decisions, its feedback sources take presses.
pub struct Device<'a, 'r> {
    room: NonNull<DeviceRoom>,
    _borrows: PhantomData<(&'a [u8], &'r mut DeviceRoom, &'r mut Kept)>,
}

impl<'a, 'r> Device<'a, 'r> {
    /// `Error::Bundle` for a bundle that cannot run, `Error::Unsupported` beyond the limits n³ was compiled with,
    /// `Error::Argument` for a device with natural readers and no `kept`.
    pub fn open(
        bundle: Bundle<'a>,
        plugins: Plugins,
        room: &'r mut DeviceRoom,
        kept: Option<&'r mut Kept>,
    ) -> Result<Self> {
        let room = NonNull::from(room);
        let kept = kept.map_or(null_mut(), |k| addr_of_mut!(k.0));
        let bytes = bundle.bytes();
        // SAFETY: the room and the kept bytes are borrowed for 'r and the bundle for 'a, as long as the device.
        let code = unsafe {
            n3_device_open_sized(
                addr_of_mut!((*room.as_ptr()).device),
                size_of::<n3_device_t>(),
                bytes.as_ptr(),
                bytes.len(),
                plugins.raw(),
                kept,
                size_of::<n3_device_kept_t>(),
            )
        };
        Error::check(code)?;
        Ok(Self { room, _borrows: PhantomData })
    }

    fn device(&mut self) -> *mut n3_device_t {
        // SAFETY: the room is borrowed for the device's life, and reached only through this pointer.
        unsafe { addr_of_mut!((*self.room.as_ptr()).device) }
    }

    fn device_ref(&self) -> *const n3_device_t {
        // SAFETY: the room is borrowed for the device's life; a read-only view of it.
        unsafe { addr_of!((*self.room.as_ptr()).device) }
    }

    /// Wires `name` to a reading set by `set`; 0 until set. `Error::Missing` for a name the device does not have.
    pub fn input(&mut self, name: &str) -> Result<Input> {
        let name = c_name(name)?;
        let device = self.device();
        let k = self.wired(
            |context| {
                // SAFETY: an opened device; the name is NUL-terminated.
                unsafe { n3_device_input(device, name.as_ptr().cast(), Some(read_reading), context) }
            },
            |d| &d.read_context,
        )?;
        // SAFETY: k is an input of the device (below N3_DEVICE_MAX_NAMES), its reading a field of the room.
        let reading = unsafe { addr_of_mut!((*self.room.as_ptr()).readings[k]) };
        Error::check(unsafe { n3_device_input(device, name.as_ptr().cast(), Some(read_reading), reading.cast()) })?;
        Ok(Input(k))
    }

    /// `Error::Missing` for a name the device does not have.
    pub fn output(&mut self, name: &str) -> Result<Output> {
        let name = c_name(name)?;
        let device = self.device();
        let k = self.wired(
            |context| {
                // SAFETY: an opened device; the name is NUL-terminated.
                unsafe { n3_device_output(device, name.as_ptr().cast(), Some(act_decision), context) }
            },
            |d| &d.act_context,
        )?;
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

    /// Wires with the device's own address, a context no reading or action of the room has, and finds the input or
    /// output it went to: the C runtime wires by name and gives no index back.
    fn wired(
        &mut self,
        wire: impl FnOnce(*mut c_void) -> i32,
        contexts: fn(&n3_device_t) -> &[*mut c_void; NAMES],
    ) -> Result<usize> {
        let marker = self.device().cast::<c_void>();
        Error::check(wire(marker))?;
        // SAFETY: a plain read of the device's contexts.
        let device = unsafe { &*addr_of!((*self.room.as_ptr()).device) };
        contexts(device).iter().position(|&c| c == marker).ok_or(Error::State)
    }

    /// The tick its bundle was built for (bundle.md, 17), in microseconds: the pace the firmware keeps.
    pub fn tick_us(&self) -> u32 {
        // SAFETY: a plain read of the opened device.
        unsafe { (*self.room.as_ptr()).device.tick_us }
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

    /// A forget: the source's output's reader goes back to its bundle's readout at the next tick (16h).
    pub fn forget(&mut self, source: Feedback) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_forget(self.device(), source.0 as i32) }).map(drop)
    }

    /// A target source's target, "the value should be this now", taken at the next tick (16h, 16l). `Error::Argument`
    /// for a source of another kind or a value outside its output's range.
    pub fn target(&mut self, source: Feedback, value: i32) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_target(self.device(), source.0 as i32, value) }).map(drop)
    }

    /// A side source's side: +1 its output erred high, -1 low, taken at the next tick. `Error::Argument` otherwise.
    pub fn side(&mut self, source: Feedback, side: i32) -> Result<()> {
        // SAFETY: an opened device.
        Error::check(unsafe { n3_device_side(self.device(), source.0 as i32, side) }).map(drop)
    }

    /// Ends an acting output's teaching at the next tick (16l). `Error::Missing` for a name the device does not have,
    /// `Error::Argument` for an output that decides.
    pub fn taught(&mut self, output: &str) -> Result<()> {
        let name = c_name(output)?;
        // SAFETY: an opened device; the name is NUL-terminated.
        Error::check(unsafe { n3_device_taught(self.device(), name.as_ptr().cast()) }).map(drop)
    }

    /// A reference day for an acting output from the next tick: a copy at work on another unit (16i, 16l).
    pub fn reference(&mut self, output: &str) -> Result<()> {
        let name = c_name(output)?;
        // SAFETY: an opened device; the name is NUL-terminated.
        Error::check(unsafe { n3_device_reference(self.device(), name.as_ptr().cast()) }).map(drop)
    }

    /// The length of what the readers learnt as bytes to keep across restarts (16i).
    pub fn save_len(&self) -> Result<usize> {
        self.written(n3_device_save, None)
    }

    /// What the readers learnt (16i), written into `out`. `Error::Argument` when `out` is shorter than `save_len`.
    pub fn save(&self, out: &mut [u8]) -> Result<usize> {
        self.written(n3_device_save, Some(out))
    }

    /// Takes saved bytes back on a device of the same bundle: `Error::Bundle` otherwise, and then nothing changes.
    pub fn restore(&mut self, saved: &[u8]) -> Result<()> {
        // SAFETY: an opened device; the runtime reads within the bytes' length.
        Error::check(unsafe { n3_device_restore(self.device(), saved.as_ptr(), saved.len()) }).map(drop)
    }

    /// The length of the device's days as bytes to keep (16k).
    pub fn save_days_len(&self) -> Result<usize> {
        self.written(n3_device_save_days, None)
    }

    /// The place in the day, the nights run and health's record (16k), written into `out`.
    pub fn save_days(&self, out: &mut [u8]) -> Result<usize> {
        self.written(n3_device_save_days, Some(out))
    }

    /// Takes the days back on a device of the same bundle: `Error::Bundle` otherwise, and then nothing changes.
    pub fn restore_days(&mut self, saved: &[u8]) -> Result<()> {
        // SAFETY: an opened device; the runtime reads within the bytes' length.
        Error::check(unsafe { n3_device_restore_days(self.device(), saved.as_ptr(), saved.len()) }).map(drop)
    }

    /// A save-like call: into `out`, or its length probed when `out` is None.
    fn written(
        &self,
        save: unsafe extern "C" fn(*const n3_device_t, *mut u8, usize, *mut usize) -> i32,
        out: Option<&mut [u8]>,
    ) -> Result<usize> {
        let mut written = 0usize;
        let (at, len) = out.map_or((core::ptr::null_mut(), 0), |o| (o.as_mut_ptr(), o.len()));
        // SAFETY: an opened device; the runtime writes within `len` bytes of `at`, or probes with NULL.
        Error::check(unsafe { save(self.device_ref(), at, len, &mut written) })?;
        Ok(written)
    }

    /// The length of a snapshot of what the device learnt now (arithmetic.md 16i).
    pub fn snapshot_len(&self) -> Result<usize> {
        self.written(n3_device_snapshot, None)
    }

    /// What the device learnt as a snapshot (16i, decision 67), for the firmware to carry to this unit or another of
    /// its bundle: the bytes written into `out`. `Error::Argument` when `out` is shorter than `snapshot_len`.
    pub fn snapshot(&self, out: &mut [u8]) -> Result<usize> {
        self.written(n3_device_snapshot, Some(out))
    }

    /// Takes a snapshot back whole (16i): `Error::Bundle` for a damaged one, another bundle's or another version's,
    /// and then nothing changes. On another unit, the firmware then starts a reference day for each output that acts.
    pub fn load(&mut self, snapshot: &[u8]) -> Result<()> {
        // SAFETY: an opened device; the runtime reads within the snapshot's length.
        Error::check(unsafe { n3_device_load(self.device(), snapshot.as_ptr(), snapshot.len()) }).map(drop)
    }

    /// One tick. `Error::State` while an input is not wired.
    pub fn tick(&mut self) -> Result<Tick> {
        let room = self.room.as_ptr();
        // SAFETY: the room's fields, apart; the C runtime acts through the contexts the room's own fields gave.
        unsafe {
            (*room).acted = [NOT_ACTED; NAMES];
            Error::check(n3_device_tick(addr_of_mut!((*room).device), addr_of_mut!((*room).report)))?;
            let report = &*addr_of!((*room).report);
            let device = &*addr_of!((*room).device);
            let acts = (0..device.n_outputs as usize)
                .filter(|&k| device.reader_acting[device.output_reader[k] as usize] != NOT_KEPT)
                .fold(0u16, |bits, k| bits | 1 << k);
            Ok(Tick {
                decisions: report.decisions,
                acted: (*room).acted,
                acting: report.acting.map(|a| Acting {
                    value: a.value,
                    phase: a.phase,
                    gate_open: a.gate_open != 0,
                    usable: a.usable != 0,
                }),
                acts,
                presses: report.presses,
                learnt: report.learnt,
                targets: report.targets,
                sides: report.sides,
                taught: report.taught,
                referenced: report.referenced,
                night: report.night != 0,
            })
        }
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

unsafe extern "C" fn act_decision(context: *mut c_void, value: i32) {
    // SAFETY: wired by Device::output to one of its room's actions.
    unsafe { *context.cast::<i32>() = value };
}
