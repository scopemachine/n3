use core::ffi::CStr;
use core::fmt;
use core::ptr::addr_of;

use n3_sys::*;

use crate::{Error, Result};

/// A front plug-in the runtime offers (front.md, 3).
#[derive(Clone, Copy)]
pub struct Plugin(pub(crate) &'static n3_front_plugin_t);

impl Plugin {
    pub fn name(&self) -> &'static str {
        // SAFETY: Plugins yields only records with a name, and names are ASCII (front.md, 1).
        unsafe { CStr::from_ptr(self.0.name) }.to_str().unwrap_or("")
    }

    pub fn version(&self) -> u16 {
        self.0.version
    }
}

impl fmt::Debug for Plugin {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{} {}", self.name(), self.version())
    }
}

/// The plug-ins a runtime offers: the only ones its fronts may name.
#[derive(Clone, Copy)]
pub struct Plugins(&'static n3_plugins_t);

impl Plugins {
    /// What this build of the runtime offers: n³'s operations (graph) and, built from the folder `n3 build` wrote for a
    /// device (N3_BUILT), the cores of the device's intakes.
    pub fn standard() -> Self {
        // SAFETY: a constant of the C runtime.
        Self(unsafe { &*addr_of!(n3_standard_plugins) })
    }

    /// The set's plug-ins compiled at this runtime's sizes, as the runtime offers them (front.md, 3).
    pub fn iter(self) -> impl Iterator<Item = Plugin> {
        let set = self.0;
        (0..set.count as usize).filter_map(move |i| {
            // SAFETY: `list` holds `count` entries; an entry is NULL or a plug-in record.
            let record = unsafe { (*set.list.add(i)).as_ref()? };
            let sizes = (record.plugin_bytes as usize, record.declared_bytes as usize);
            let own = (size_of::<n3_front_plugin_t>(), size_of::<n3_front_declared_t>());
            (sizes == own && !record.name.is_null()).then_some(Plugin(record))
        })
    }

    pub(crate) fn raw(self) -> *const n3_plugins_t {
        self.0
    }

    /// `Error::Unsupported` when the set does not offer it.
    pub fn find(self, name: &str, version: u16) -> Result<Plugin> {
        self.iter().find(|p| p.name() == name && p.version() == version).ok_or(Error::Unsupported)
    }
}
