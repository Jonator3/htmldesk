//! htmldesk patch: `libasound.so.2` is loaded when the first function is called, instead of being
//! linked. So the extension also loads on a system without ALSA (there is just no sound), and a wheel
//! uses the system's library, which knows where that system keeps its ALSA plugins.

use core::ffi::{c_char, c_void};
use core::ptr;
use core::sync::atomic::{AtomicPtr, Ordering};

/// Marks a library or function that was looked for and is not there.
const MISSING: *mut c_void = 1 as *mut c_void;

static LIBRARY: AtomicPtr<c_void> = AtomicPtr::new(ptr::null_mut());

fn library() -> *mut c_void {
    let known = LIBRARY.load(Ordering::Acquire);
    if !known.is_null() {
        return known;
    }
    // Two threads may both get here: `dlopen` gives both the same library.
    let found = unsafe { libc::dlopen(c"libasound.so.2".as_ptr(), libc::RTLD_NOW | libc::RTLD_LOCAL) };
    let found = if found.is_null() { MISSING } else { found };
    LIBRARY.store(found, Ordering::Release);
    found
}

pub struct Symbol {
    name: &'static str,
    address: AtomicPtr<c_void>,
}

impl Symbol {
    /// `name` ends with a NUL.
    pub const fn new(name: &'static str) -> Self {
        Self { name, address: AtomicPtr::new(ptr::null_mut()) }
    }

    pub fn get(&self) -> Option<*mut c_void> {
        let mut address = self.address.load(Ordering::Acquire);
        if address.is_null() {
            let library = library();
            address = if library == MISSING {
                MISSING
            } else {
                let found = unsafe { libc::dlsym(library, self.name.as_ptr().cast::<c_char>()) };
                if found.is_null() { MISSING } else { found }
            };
            self.address.store(address, Ordering::Release);
        }
        (address != MISSING).then_some(address)
    }
}

/// What a function returns when it is not there: an error code, else nothing.
pub trait Missing {
    fn missing(name: &str) -> Self;
}

macro_rules! missing {
    ($($ty:ty => $value:expr),* $(,)?) => {
        $(impl Missing for $ty {
            fn missing(_: &str) -> Self {
                $value
            }
        })*
    };
}

missing! {
    () => (),
    i32 => -libc::ENODEV,
    i64 => -(libc::ENODEV as i64),
    isize => -(libc::ENODEV as isize),
    i16 => 0,
    u8 => 0,
    i8 => 0,
    u16 => 0,
    u32 => 0,
    u64 => 0,
    usize => 0,
    f32 => 0.0,
    f64 => 0.0,
    crate::snd_pcm_sync_id_t => unsafe { core::mem::zeroed() },
    crate::snd_local_error_handler_t => None,
    crate::snd_htimestamp_t => unsafe { core::mem::zeroed() },
    crate::snd_mixer_event_t => None,
    crate::snd_mixer_compare_t => None,
}

impl<T> Missing for *mut T {
    fn missing(_: &str) -> Self {
        ptr::null_mut()
    }
}

impl<T> Missing for *const T {
    fn missing(name: &str) -> Self {
        // Its callers expect a text for every error code.
        if name == "snd_strerror\0" {
            return c"ALSA (libasound.so.2) is not installed".as_ptr().cast();
        }
        ptr::null()
    }
}

/// Takes the place of `unsafe extern "C" { ... }` in the generated bindings.
macro_rules! lazy {
    ($($(#[$meta:meta])* pub fn $name:ident($($arg:ident: $ty:ty),* $(,)?) $(-> $ret:ty)?;)*) => {
        $($(#[$meta])*
        pub unsafe extern "C" fn $name($($arg: $ty),*) $(-> $ret)? {
            const NAME: &str = concat!(stringify!($name), "\0");
            static SYMBOL: crate::lazy::Symbol = crate::lazy::Symbol::new(NAME);
            match SYMBOL.get() {
                Some(address) => unsafe {
                    core::mem::transmute::<
                        *mut core::ffi::c_void,
                        unsafe extern "C" fn($($ty),*) $(-> $ret)?,
                    >(address)($($arg),*)
                },
                None => crate::lazy::Missing::missing(NAME),
            }
        })*
    };
}
