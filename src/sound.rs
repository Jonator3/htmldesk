//! Sound: one audio engine (rodio) for app sounds and system sounds.
//!
//! The output device lives on its own thread for the life of the process, so playing never
//! blocks Python and a busy handler does not make the sound stutter. `HTMLDESK_AUDIO=null`
//! swaps the device for a silent one that consumes samples at real-time speed; the tests use
//! it on machines without sound.

use std::fs::File;
use std::io::BufReader;
use std::num::NonZero;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::mpsc;
use std::sync::{Arc, Mutex, OnceLock, Weak};
use std::time::Duration;

use pyo3::create_exception;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use rodio::source::{Source, Zero};
use rodio::mixer::Mixer;
use rodio::{Decoder, DeviceSinkBuilder, Player};

create_exception!(
    _native,
    SoundError,
    PyRuntimeError,
    "A sound could not be opened, decoded or played."
);

/// What the engine reports about itself: `"null"`, `"device"`, or the reason it failed.
static STATUS: OnceLock<String> = OnceLock::new();
static MIXER: OnceLock<Result<Mixer, String>> = OnceLock::new();
/// Master volume as `f32` bits.
static MASTER: AtomicU32 = AtomicU32::new(0x3f80_0000); // 1.0
static VOICES: Mutex<Vec<Weak<Voice>>> = Mutex::new(Vec::new());

fn master() -> f32 {
    f32::from_bits(MASTER.load(Ordering::Relaxed))
}

/// Start the audio thread once and return the mixer sounds are added to.
fn mixer() -> PyResult<Mixer> {
    let result = MIXER.get_or_init(|| {
        let (tx, rx) = mpsc::channel::<Result<Mixer, String>>();
        let null = std::env::var("HTMLDESK_AUDIO").is_ok_and(|v| v == "null");
        let spawned = std::thread::Builder::new()
            .name("htmldesk-audio".into())
            .spawn(move || audio_thread(null, tx));
        if let Err(e) = spawned {
            return Err(format!("could not start the audio thread: {e}"));
        }
        rx.recv()
            .unwrap_or_else(|_| Err("the audio thread stopped".into()))
    });
    match result {
        Ok(mixer) => Ok(mixer.clone()),
        Err(reason) => Err(SoundError::new_err(reason.clone())),
    }
}

fn audio_thread(null: bool, tx: mpsc::Sender<Result<Mixer, String>>) {
    if null {
        let channels = NonZero::new(2u16).unwrap();
        let rate = NonZero::new(44_100u32).unwrap();
        let (mixer, mut source) = rodio::mixer::mixer(channels, rate);
        mixer.add(Zero::new(channels, rate)); // keeps the mixer from ending
        let _ = STATUS.set("null".into());
        let _ = tx.send(Ok(mixer));
        // 10 ms of samples every 10 ms: sounds last as long as they would on a real device.
        let chunk = 44_100 * 2 / 100;
        loop {
            for _ in 0..chunk {
                if source.next().is_none() {
                    break;
                }
            }
            std::thread::sleep(Duration::from_millis(10));
        }
    }
    use rodio::cpal::{available_hosts, host_from_id};
    if !available_hosts().into_iter().any(|id| host_from_id(id).is_ok()) {
        // Opening the default device would panic in cpal.
        let reason = "no audio output: ALSA (libasound.so.2) is not installed or does not work";
        let _ = STATUS.set(reason.into());
        let _ = tx.send(Err(reason.into()));
        return;
    }
    match DeviceSinkBuilder::open_default_sink() {
        Ok(mut sink) => {
            sink.log_on_drop(false);
            let _ = STATUS.set("device".into());
            let _ = tx.send(Ok(sink.mixer().clone()));
            // The device stops when `sink` is dropped, so this thread must not end.
            loop {
                std::thread::park();
            }
        }
        Err(e) => {
            let reason = format!("no audio output: {e}");
            let _ = STATUS.set(reason.clone());
            let _ = tx.send(Err(reason));
        }
    }
}

/// One playing (or paused) sound: the player and the volume the app asked for. The master
/// volume is applied on top.
struct Voice {
    player: Mutex<Option<Player>>,
    base: Mutex<f32>,
}

impl Voice {
    fn apply_volume(&self) {
        let base = *self.base.lock().unwrap();
        if let Some(player) = self.player.lock().unwrap().as_ref() {
            player.set_volume(base * master());
        }
    }
}

fn register(voice: &Arc<Voice>) {
    let mut all = VOICES.lock().unwrap();
    all.retain(|w| w.strong_count() > 0);
    all.push(Arc::downgrade(voice));
}

fn open(path: &PathBuf) -> PyResult<BufReader<File>> {
    Ok(BufReader::new(File::open(path)?))
}

/// A sound file. Created by `htmldesk.Sound`, which checks the path first.
#[pyclass(unsendable, name = "_Sound")]
pub struct PySound {
    path: PathBuf,
    looping: bool,
    volume: f32,
    duration: Option<f64>,
    voice: Option<Arc<Voice>>,
}

#[pymethods]
impl PySound {
    #[new]
    #[pyo3(signature = (path, looping=false, volume=1.0))]
    fn new(path: PathBuf, looping: bool, volume: f32) -> PyResult<Self> {
        // Open and probe the file now, so a bad file fails here and not at play().
        let decoder = Decoder::new(open(&path)?)
            .map_err(|e| SoundError::new_err(format!("{}: {e}", path.display())))?;
        let duration = decoder.total_duration().map(|d| d.as_secs_f64());
        Ok(Self {
            path,
            looping,
            volume: volume.clamp(0.0, 1.0),
            duration,
            voice: None,
        })
    }

    /// Start from the beginning, or resume when paused. Does nothing while playing.
    fn play(&mut self) -> PyResult<()> {
        if let Some(voice) = &self.voice {
            let guard = voice.player.lock().unwrap();
            if let Some(player) = guard.as_ref() {
                if player.is_paused() {
                    player.play();
                    return Ok(());
                }
                if !player.empty() {
                    return Ok(());
                }
            }
        }
        let mixer = mixer()?;
        let player = Player::connect_new(&mixer);
        let reader = open(&self.path)?;
        let err = |e| SoundError::new_err(format!("{}: {e}", self.path.display()));
        if self.looping {
            player.append(Decoder::new_looped(reader).map_err(err)?);
        } else {
            player.append(Decoder::new(reader).map_err(err)?);
        }
        let voice = Arc::new(Voice {
            player: Mutex::new(Some(player)),
            base: Mutex::new(self.volume),
        });
        voice.apply_volume();
        register(&voice);
        self.voice = Some(voice);
        Ok(())
    }

    fn pause(&self) {
        if let Some(voice) = &self.voice
            && let Some(player) = voice.player.lock().unwrap().as_ref()
        {
            player.pause();
        }
    }

    /// Stop and forget the position: the next `play()` starts again from the beginning.
    fn stop(&mut self) {
        if let Some(voice) = self.voice.take()
            && let Some(player) = voice.player.lock().unwrap().take()
        {
            player.stop();
        }
    }

    #[getter]
    fn volume(&self) -> f32 {
        self.volume
    }

    #[setter]
    fn set_volume(&mut self, volume: f32) {
        self.volume = volume.clamp(0.0, 1.0);
        if let Some(voice) = &self.voice {
            *voice.base.lock().unwrap() = self.volume;
            voice.apply_volume();
        }
    }

    #[getter]
    fn looping(&self) -> bool {
        self.looping
    }

    /// Length in seconds, or `None` when the format does not say.
    #[getter]
    fn duration(&self) -> Option<f64> {
        self.duration
    }

    #[getter]
    fn paused(&self) -> bool {
        self.voice
            .as_ref()
            .and_then(|v| v.player.lock().unwrap().as_ref().map(|p| p.is_paused()))
            .unwrap_or(false)
    }

    /// Sound is coming out: started, not paused, not at the end.
    #[getter]
    fn playing(&self) -> bool {
        self.voice
            .as_ref()
            .and_then(|v| {
                v.player
                    .lock()
                    .unwrap()
                    .as_ref()
                    .map(|p| !p.is_paused() && !p.empty())
            })
            .unwrap_or(false)
    }

    /// Nothing left to play and not paused (never started, stopped, or played to the end).
    #[getter]
    fn finished(&self) -> bool {
        match &self.voice {
            None => true,
            Some(voice) => match voice.player.lock().unwrap().as_ref() {
                None => true,
                Some(player) => !player.is_paused() && player.empty(),
            },
        }
    }

    /// Position in seconds.
    #[getter]
    fn position(&self) -> f64 {
        self.voice
            .as_ref()
            .and_then(|v| {
                v.player
                    .lock()
                    .unwrap()
                    .as_ref()
                    .map(|p| p.get_pos().as_secs_f64())
            })
            .unwrap_or(0.0)
    }
}

impl Drop for PySound {
    /// A sound that is played and then forgotten finishes on its own. A looping one would
    /// never finish, and a paused one has nobody to resume it, so those stop.
    fn drop(&mut self) {
        let Some(voice) = self.voice.take() else {
            return;
        };
        let Some(player) = voice.player.lock().unwrap().take() else {
            return;
        };
        if self.looping || player.is_paused() || player.empty() {
            player.stop();
        } else {
            player.detach();
        }
    }
}

/// `htmldesk.set_volume(v)`: the master volume (0.0 to 1.0) for every sound, also those playing.
#[pyfunction]
pub fn set_master_volume(volume: f32) {
    MASTER.store(volume.clamp(0.0, 1.0).to_bits(), Ordering::Relaxed);
    let mut all = VOICES.lock().unwrap();
    all.retain(|w| w.strong_count() > 0);
    for voice in all.iter().filter_map(Weak::upgrade) {
        voice.apply_volume();
    }
}

#[pyfunction]
pub fn master_volume() -> f32 {
    master()
}

/// `"null"` (silent test device), `"device"` (a real output) or the reason there is none.
/// Starts the audio engine if it has not started yet.
#[pyfunction]
pub fn audio_status() -> String {
    let _ = mixer();
    STATUS
        .get()
        .cloned()
        .unwrap_or_else(|| "not started".into())
}
